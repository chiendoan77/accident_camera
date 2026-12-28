from datetime import datetime
from pathlib import Path

import yaml


def record(cfg, results, first_ratio):
    videos = {}
    for r in results:
        peak = max((w.score for w in r.windows), default=None)
        videos[r.source.name] = {
            "status": "ERROR" if r.error else "WIN" if r.best else "LOSS",
            "channels": r.scenes.channels if r.scenes is not None else None,
            "t_s": round(r.best.start / r.fps, 3) if r.best else None,
            "max_score": round(peak, 6) if peak is not None else None,
            "camera": r.camera,
            "passes": r.passes,
            "warnings": r.notes,
            "error": r.error or None,
        }
    entry = {
        "finished_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "first_win_ratio": first_ratio,
        "videos": videos,
        "config": cfg,
    }
    path = Path(cfg["paths"]["tuning_log"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\n---\n" + yaml.safe_dump(entry, allow_unicode=True, sort_keys=False))
