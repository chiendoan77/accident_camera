import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

import yaml

import main
from thuat_toan.src import bao_cao as report, dau_vao, drive, lay_mau, xu_ly
from thuat_toan.src.su_kien import find_events, iou, load_roi, plan_clips


class DetectionTests(unittest.TestCase):
    def setUp(self):
        self.cfg = yaml.safe_load(main.CONFIG.read_text(encoding="utf-8"))["detect"]
        self.box = [0, 0, 10, 10, .9, 0]

    def data(self, hits, count, fps=30):
        rate = lay_mau.sample_rate(fps, self.cfg)
        return dict(fps=fps, duration=count/rate, indices=[round(i*fps/rate) for i in range(count)], flow=[None]*count,
                    samples=[(i/rate, 1., [self.box] if i in hits else []) for i in range(count)])

    def test_model_selects_accident_by_name_only(self):
        model = Mock(names={0: "No Accident", 1: "Accident"})
        model.predict.return_value = [Mock()]
        acc_id = lay_mau.accident_class(model)
        list(lay_mau.infer([(0., 1., object())], model, acc_id, self.cfg))
        self.assertEqual(model.predict.call_args.kwargs["classes"], [1])

    def test_conf_cli(self):
        for value in ("0.68", "68%", "0,68"):
            _, args = dau_vao.arguments(["--conf", value], self.cfg)
            self.assertAlmostEqual(args.conf, .68)
        with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
            dau_vao.arguments(["--conf", "120%"], self.cfg)

    def test_source_rate_floor(self):
        for fps, expected in [(60, 6), (30, 3), (29.97, 2), (25, 2), (5, 1)]:
            self.assertEqual(lay_mau.sample_rate(fps, self.cfg), expected)
        self.cfg["fps_divisor"] = 5
        self.assertEqual(lay_mau.sample_rate(30, self.cfg), 6)

    def test_consecutive_in_sliding_window(self):
        for cam in ("cctv", "dash"):
            for hits in ([], [0, 1], [0, 2, 4], [0, 1, 3, 4]):
                self.assertEqual(find_events(self.data(hits, 6), cam, self.cfg), [])
            timeline = []
            events = find_events(self.data([4, 5, 6, 7], 9), cam, self.cfg, timeline=timeline)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["time"], 2.)
            self.assertEqual(events[0]["last"], 7/3)
            self.assertEqual([s["ready"] for s in timeline], [0, 0, 0, 0, 0, 0, 1, 1, 0])

    def test_low_fps_and_window_boundary(self):
        self.assertFalse(find_events(self.data(range(4), 4, 9), "dash", self.cfg))
        self.cfg["window_s"] = 3
        self.assertTrue(find_events(self.data(range(4), 4, 9), "dash", self.cfg))
        self.cfg["min_consecutive"] = 4
        self.assertFalse(find_events(self.data(range(4), 4, 9), "dash", self.cfg))

    def test_only_one_hit_per_sample_independent_of_track_id(self):
        samples = self.data([0, 1], 3)
        samples["samples"][0] = (0, 1., [self.box]*4)
        self.assertFalse(find_events(samples, "cctv", self.cfg))
        samples["samples"][2] = (2/3, 1., [[30, 0, 40, 10, .75, 0]])
        self.assertTrue(find_events(samples, "cctv", self.cfg))
        self.assertAlmostEqual(iou([0, 0, 2, 2], [1, 0, 3, 2]), 1/3)

    def test_inclusive_confidence_and_reset(self):
        self.box[4] = .5
        data = self.data(range(5), 5)
        self.assertEqual(len(find_events(data, "dash", self.cfg)), 1)
        data["samples"][2] = (2/3, 1., [[0, 0, 10, 10, .4999, 0]])
        self.assertFalse(find_events(data, "dash", self.cfg))
        self.cfg["confidence"] = .49
        self.assertTrue(find_events(data, "dash", self.cfg))
        self.cfg["confidence"] = .51
        self.assertFalse(find_events(data, "dash", self.cfg))

    def test_roi_bottom_center(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roi.json"
            path.write_text("[[0, 8], [10, 8], [10, 12], [0, 12]]")
            polygon = load_roi(path)
        data = self.data(range(4), 4)
        self.assertTrue(find_events(data, "cctv", self.cfg, polygon))
        self.assertFalse(find_events(data, "cctv", self.cfg, polygon + 20))

    def test_one_alarm_per_continuous_run(self):
        data = self.data([*range(10), 11, 12, 13], 14)
        events = find_events(data, "dash", self.cfg)
        self.assertEqual([e["time"] for e in events], [2/3, 13/3])
        self.assertEqual(len(plan_clips(events, data["duration"], data["fps"], self.cfg)), 2)

    def test_clip_pairs_include_trigger_and_keep_overlaps(self):
        events = [dict(time=t, level="xac_nhan", conf=.8) for t in (7.9, 8.9)]
        clips = plan_clips(events, 20, 10, self.cfg)
        self.assertEqual(len(clips), 2)
        for i, clip in enumerate(clips):
            self.assertAlmostEqual(clip["window_start"], 6 + i)
            self.assertAlmostEqual(clip["window_end"], 8 + i)
            self.assertAlmostEqual(clip["start"], 2 + i)
            self.assertAlmostEqual(clip["end"], 11 + i)
            self.assertEqual(clip["note"], "")
        self.cfg.update(pre_s=2, window_s=1, post_s=1)
        clip = plan_clips(events, 20, 10, self.cfg)[0]
        self.assertAlmostEqual(clip["end"] - clip["start"], 4)

    def test_clip_bounds_near_start_end_and_short_source(self):
        events = [dict(time=t, level="xac_nhan", conf=.8) for t in (1., 9.9)]
        first, last = plan_clips(events, 10, 10, self.cfg)
        self.assertEqual((first["start"], first["window_start"], first["end"]), (0, 0, 5))
        self.assertEqual((last["start"], last["window_end"], last["end"]), (4, 10, 10))
        self.assertIn("trước", first["note"])
        self.assertIn("sau", last["note"])
        short = plan_clips(events[:1], 1.5, 10, self.cfg)[0]
        self.assertEqual((short["window_start"], short["window_end"]), (0, 1.5))
        self.assertIn("cửa sổ", short["note"])

    def test_failure_isolation_and_no_clip(self):
        def analyze(path, cam):
            if path.name == "bad.mp4":
                raise ValueError("bad input")
            return self.data([], 12)

        jobs = [(Path("bad.mp4"), "dash"), (Path("normal.mp4"), "dash")]
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(StringIO()), redirect_stdout(StringIO()):
            folder = Path(tmp)
            rows = xu_ly.run(jobs, folder, self.cfg, analyze)
            self.assertEqual([r[1] for r in rows], [report.ERROR, report.NEGATIVE])
            self.assertFalse(list(folder.rglob("*.mp4")))
            self.assertEqual({f.name for f in (folder / "normal").iterdir()},
                             {"normal_mp4.csv", "normal_mp4_flow.csv", "normal_mp4.png"})
            self.assertEqual(report.read_csv(folder / self.cfg["summary"])[1]["so_clip"], "0")

    def test_grouped_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            path = Path("cam.01.mp4")
            timeline = []
            events = find_events(self.data(range(20), 30), "cctv", self.cfg, timeline=timeline)
            clips = plan_clips(events, 10, 30, self.cfg)
            with patch.object(report, "ffmpeg", side_effect=lambda *args: args[-1].write_bytes(b"clip")):
                report.export(path, out, clips, events, self.cfg, "cctv", timeline)
            self.assertEqual(list(out.iterdir()), [out / "cam.01"])
            folder = out / "cam.01"
            review = folder / "cam_01_mp4.csv"
            clip = folder / report.read_reviews(review)[0]["clip"]
            self.assertEqual(clip.read_bytes(), b"clip")
            alert = folder / report.read_reviews(review)[0]["clip_cua_so"]
            self.assertEqual(alert.read_bytes(), b"clip")
            motion = folder / "cam_01_mp4_tracking.csv"
            self.assertEqual(set(folder.iterdir()), {clip, alert, review, motion, review.with_suffix(".png")})
            tracking = report.read_csv(motion)
            samples = report.read_csv(review)
            self.assertEqual(len(samples), 30)
            self.assertEqual(tracking[0]["track_ids"], "1")
            self.assertNotIn("track_ids", samples[0])
            self.assertEqual(samples[2]["clip_cua_so"], alert.name)
            self.assertEqual(samples[2]["canh_bao"], "xac_nhan")
            self.assertEqual(samples[2]["so_mau_lien_tiep"], "3")
            self.assertEqual(samples[2]["accident_2s"], "1")
            self.assertEqual(samples[3]["canh_bao"], "")
            self.assertEqual(samples[-1]["accident_2s"], "0")
            self.assertEqual(tracking[-1]["track_count"], "0")
            self.assertEqual(len(report.read_reviews(review)), 1)

    def test_failed_export_leaves_previous_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            path = Path("cam.mp4")
            timeline = []
            find_events(self.data([], 1), "dash", self.cfg, timeline=timeline)
            report.export(path, out, [], [], self.cfg, "dash", timeline)
            def fail(*args):
                args[-1].write_bytes(b"partial")
                if "accident" in args[-1].name:
                    raise RuntimeError("encoding failed")
            with patch.object(report, "ffmpeg", side_effect=fail), self.assertRaises(RuntimeError):
                events = [dict(time=0., level="xac_nhan", conf=.8)]
                report.export(path, out, plan_clips(events, 1., 30, self.cfg), events, self.cfg, "dash", timeline)
            self.assertEqual({p.name for p in (out / "cam").iterdir()}, {"cam_mp4.csv", "cam_mp4.png", "cam_mp4_flow.csv"})

    def test_overlapping_pairs_share_reports_and_keep_separate_reviews(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            source = Path("cam.mp4")
            samples = self.data([20, 21, 22, 25, 26, 27], 45)
            timeline = []
            events = find_events(samples, "dash", self.cfg, timeline=timeline)
            clips = plan_clips(events, samples["duration"], samples["fps"], self.cfg)
            with patch.object(report, "ffmpeg", side_effect=lambda *args: args[-1].write_bytes(b"clip")):
                report.export(source, out, clips, events, self.cfg, "dash", timeline)
            folder = out / "cam"
            self.assertEqual(len(list(folder.glob("*.png"))), 1)
            self.assertEqual(len(list(folder.glob("*.csv"))), 2)
            self.assertEqual(len(list(folder.glob("*.mp4"))), 4)
            motion = report.read_csv(folder / "cam_mp4_flow.csv")
            self.assertTrue(any(r["truoc_canh_bao"] == "1; 2" for r in motion))
            table = folder / "cam_mp4.csv"
            rows = report.read_csv(table)
            self.assertEqual([i for i, r in enumerate(rows) if r["clip"]], [22, 27])
            for r in (rows[22], rows[27]):
                self.assertTrue((folder / r["clip_cua_so"]).is_file())
                self.assertTrue((folder / r["clip"]).is_file())
                self.assertAlmostEqual(float(r["den_giay"]) - float(r["tu_giay"]), 9)
                self.assertAlmostEqual(float(r["den_giay_cua_so"]) - float(r["tu_giay_cua_so"]), 2)
            report.update_labels(out, [(source.name, "dash", samples["duration"])], self.cfg)
            rows[27]["duyet"] = "dung"
            report.write_csv(table, list(rows[0]), [list(r.values()) for r in rows])
            self.assertEqual(drive.artifacts(folder, self.cfg), [table, folder / rows[27]["clip"]])

    def test_labels_and_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            video = "example.mp4"
            report.write_csv(out / self.cfg["labels"], report.LABELS,
                             [[video, "dash", 3600, "8; 120", "40", "test"]])
            report.update_labels(out, [(video, "dash", 3600)], self.cfg)
            report.write_csv(out / self.cfg["summary"], report.SUMMARY,
                             [[video, report.CONFIRMED, "8.5; 40", .9, 2]])
            report.write_csv(out / report.review_name(video, self.cfg), report.REVIEW,
                             [["a.mp4", 3, 16, "xac_nhan", .9, "dung"],
                              ["b.mp4", 35, 48, "nghi_ngo", .8, "sai"]])
            text = StringIO()
            with redirect_stdout(text):
                metrics = report.evaluate(out, self.cfg, "dash")
            self.assertEqual(metrics["dash"]["coverage"], .5)
            self.assertEqual(metrics["dash"]["missed"], [(video, 120.)])
            self.assertEqual(metrics["dash"]["false_per_hour"], 1.)
            self.assertEqual(metrics["dash"]["delays"][0]["delay_s"], .5)
            self.assertIn("1/2", text.getvalue())
            self.assertIn("1.00 báo giả/giờ", text.getvalue())
            self.assertIn("+0.500s", text.getvalue())
            table = out / report.review_name(video, self.cfg)
            (out / "example").mkdir()
            table.rename(out / "example" / table.name)
            with redirect_stdout(StringIO()) as nested:
                report.evaluate(out, self.cfg, "dash")
            self.assertEqual(text.getvalue(), nested.getvalue())

    def test_main_selects_local_videos_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            camera = root / "dash"
            camera.mkdir()
            first = camera / "cam 01.mp4"
            second = root / "cam 02.mp4"
            model = root / "model.pt"
            for path in (first, second, model):
                path.touch()
            with patch.object(xu_ly, "process", return_value=[]) as process, \
                    patch.object(drive, "connect") as connect, redirect_stdout(StringIO()):
                code = main.main([str(first), "--model", str(model), second.as_uri(), str(camera)])
            self.assertEqual(code, 0)
            self.assertEqual(process.call_args.args[0], [(first, "dash"), (second, "cctv")])
            connect.assert_not_called()

    def test_sample_flow_and_missing_motion(self):
        data = self.data([1], 2)
        data["flow"] = [None, 4.25]
        timeline = []
        events = find_events(data, "dash", self.cfg, timeline=timeline)
        rows = list(report.sample_rows(timeline, events, {}))
        motion = list(report.motion_rows(timeline, "dash", [dict(start=0, window_start=.3)]))
        self.assertEqual(motion[0][3], "")
        self.assertEqual(motion[0][2], "1")
        self.assertEqual(motion[1][2], "")
        self.assertEqual(float(motion[1][3]), 4.25)
        self.assertEqual(float(rows[1][2]), .9)

    def test_rejects_colliding_outputs_before_processing(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(StringIO()):
            paths = [Path(tmp) / name for name in ("cam.mp4", "cam.avi")]
            for path in paths:
                path.touch()
            with self.assertRaisesRegex(SystemExit, "2"), patch.object(xu_ly, "process") as process:
                main.main([str(p) for p in paths])
            process.assert_not_called()

    def test_drive_uses_reviewed_clips_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            folder = out / "cam"
            folder.mkdir()
            report.update_labels(out, [("cam.mp4", "dash", 30)], self.cfg)
            table = folder / "cam_mp4.csv"
            rows = [["cam_mp4_002_nghi_ngo.mp4", 15, 25, "nghi_ngo", .85, "sai"],
                    ["cam_mp4_001_xac_nhan.mp4", 0, 13, "xac_nhan", .99, ""]]
            report.write_csv(table, report.REVIEW, rows)
            self.assertEqual(drive.artifacts(folder, self.cfg), [])
            clip = folder / rows[1][0]
            clip.write_bytes(b"clip")
            rows[1][-1] = "dung"
            report.write_csv(table, report.REVIEW, rows)
            self.assertEqual(drive.artifacts(folder, self.cfg), [table, clip])
            rows[1][0] = "../other.mp4"
            report.write_csv(table, report.REVIEW, rows)
            with self.assertRaises(drive.DriveError):
                drive.artifacts(folder, self.cfg)

    def test_camera_folders_and_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = dict(paths=dict(input=tmp), detect=self.cfg)
            for cam in self.cfg["cameras"]:
                folder = Path(tmp) / cam
                folder.mkdir()
                (folder / f"{cam}.mp4").touch()
            self.assertEqual([cam for _, cam in dau_vao.sources(None, None, config)], ["cctv", "dash"])
            self.assertEqual(dau_vao.sources(Path("dash.mp4"), "dash", config),
                             [(Path(tmp) / "dash" / "dash.mp4", "dash")])


if __name__ == "__main__":
    unittest.main()
