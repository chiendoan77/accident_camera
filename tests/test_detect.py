import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import yaml

import main
from thuat_toan.src import bao_cao as report, dau_vao, drive, xu_ly
from thuat_toan.src.su_kien import find_events, iou, load_roi, merge_clips


class DetectionTests(unittest.TestCase):
    def setUp(self):
        self.cfg = yaml.safe_load(main.CONFIG.read_text(encoding="utf-8"))["detect"]
        self.box = [0, 0, 10, 10, .9, 0]

    def data(self, hits, count, fps=10):
        return dict(fps=fps, duration=count/fps, indices=list(range(count)), flow=[None]*count,
                    samples=[(i/fps, 1., [self.box] if i in hits else []) for i in range(count)])

    def test_exact_half_and_upgrade(self):
        samples = self.data(range(10), 20)
        events = find_events(samples, "cctv", self.cfg)
        self.assertEqual(len(events), 1)
        self.assertEqual((events[0]["level"], events[0]["time"]), ("xac_nhan", 1.9))
        samples = self.data(range(9), 20)
        self.assertEqual(find_events(samples, "cctv", self.cfg)[0]["level"], "nghi_ngo")

    def test_short_and_low_fps(self):
        self.assertFalse(find_events(self.data(range(3), 3), "dash", self.cfg))
        for fps, n in [(10, 4), (5, 3)]:
            events = find_events(self.data(range(n), n, fps), "dash", self.cfg)
            self.assertEqual(events[0]["level"], "nghi_ngo")

    def test_scene_change_and_one_hit_per_sample(self):
        samples = self.data(range(4), 4)
        samples["samples"][2] = (.2, 0., [self.box])
        self.assertFalse(find_events(samples, "dash", self.cfg))
        self.assertFalse(find_events(dict(fps=10, samples=[(0, 1., [self.box]*4)]), "dash", self.cfg))

    def test_confidence(self):
        self.box[4] = self.cfg["cameras"]["dash"]["peak"] - .01
        self.assertFalse(find_events(self.data(range(10), 10), "dash", self.cfg))
        self.assertAlmostEqual(iou([0, 0, 2, 2], [1, 0, 3, 2]), 1/3)

    def test_roi_bottom_center(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roi.json"
            path.write_text("[[0, 8], [10, 8], [10, 12], [0, 12]]")
            polygon = load_roi(path)
        data = self.data(range(4), 4)
        self.assertTrue(find_events(data, "cctv", self.cfg, polygon))
        self.assertFalse(find_events(data, "cctv", self.cfg, polygon + 20))

    def test_cooldown(self):
        data = self.data([0, 1, 2, 3, 30, 31, 32, 33], 34)
        self.assertEqual(len(find_events(data, "dash", self.cfg)), 1)
        self.cfg["cameras"]["dash"]["cooldown_s"] = 2
        self.assertEqual(len(find_events(data, "dash", self.cfg)), 2)

    def test_merge_and_clip_bounds(self):
        events = [dict(start=2, time=3, level="nghi_ngo", conf=.8),
                  dict(start=12, time=14, level="xac_nhan", conf=.9)]
        self.assertEqual(merge_clips(events, 16, self.cfg),
                         [dict(start=0, end=16, level="xac_nhan", conf=.9)])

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
            self.assertTrue((folder / "normal" / "normal_mp4.csv").is_file())
            self.assertEqual(report.read_csv(folder / self.cfg["summary"])[1]["so_clip"], "0")

    def test_grouped_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            path = Path("cam.01.mp4")
            timeline = []
            events = find_events(self.data(range(20), 30), "cctv", self.cfg, timeline=timeline)
            clips = [dict(start=1., end=3., level="xac_nhan", conf=.95)]
            with patch.object(report, "ffmpeg", side_effect=lambda *args: args[-1].write_bytes(b"clip")):
                report.export(path, out, clips, events, self.cfg, "cctv", timeline)
            self.assertEqual(list(out.iterdir()), [out / "cam.01"])
            folder = out / "cam.01"
            review = folder / "cam_01_mp4.csv"
            clip = folder / report.read_reviews(review)[0]["clip"]
            self.assertEqual(clip.read_bytes(), b"clip")
            self.assertEqual(set(folder.iterdir()), {clip, review, review.with_suffix(".png")})
            samples = report.read_csv(review)
            self.assertEqual(len(samples), 30)
            self.assertEqual(samples[0]["track_ids"], "1")
            self.assertEqual(samples[19]["canh_bao"], "xac_nhan")
            self.assertEqual(samples[-1]["track_count"], "0")
            self.assertEqual(len(report.read_reviews(review)), 1)

    def test_failed_export_leaves_previous_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            path = Path("cam.mp4")
            timeline = [dict(frame=0, time=0., score=0., ids=[], flow=None)]
            report.export(path, out, [], [], self.cfg, "dash", timeline)
            def fail(*args):
                args[-1].write_bytes(b"partial")
                raise RuntimeError("encoding failed")
            with patch.object(report, "ffmpeg", side_effect=fail), self.assertRaises(RuntimeError):
                report.export(path, out, [dict(start=0., end=1., level="nghi_ngo", conf=.8)], [], self.cfg, "dash", timeline)
            self.assertEqual({p.name for p in (out / "cam").iterdir()}, {"cam_mp4.csv", "cam_mp4.png"})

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
        rows = list(report.sample_rows(timeline, "dash", events, []))
        self.assertEqual(rows[0][4], "")
        self.assertEqual(float(rows[1][4]), 4.25)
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
