"""Collect B-domain law snapshots without refreshing or overwriting A snapshots.

Run: python scripts/collect_b_sources.py
Raw sources are review inputs, not expert-approved legal advice.
"""
import json

from collect_sources import ROOT, collect_law, save_json

B_LAWS = {
    "equal-employment": "남녀고용평등과 일ㆍ가정 양립 지원에 관한 법률",
    "equal-employment-decree": "남녀고용평등과 일ㆍ가정 양립 지원에 관한 법률 시행령",
    "equal-employment-rule": "남녀고용평등과 일ㆍ가정 양립 지원에 관한 법률 시행규칙",
}


def main():
    manifest = ROOT / "data/source-manifest.json"
    current = json.loads(manifest.read_text(encoding="utf-8"))
    results = [collect_law(key, name) for key, name in B_LAWS.items()]
    # Publish manifest only if all three collections succeeded; existing A entries stay untouched.
    current["sources"] = [s for s in current["sources"] if s["id"] not in B_LAWS] + results
    save_json(manifest, current)


if __name__ == "__main__":
    main()
