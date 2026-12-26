from pathlib import Path

import yaml

from backend.config import ROOT


class SkillLoader:
    def __init__(self, directory=Path(__file__).parent):
        self.skills = {}
        for path in sorted(directory.glob("*/SKILL.md")):
            _, header, body = path.read_text(encoding="utf-8-sig").split("---", 2)
            meta = yaml.safe_load(header)
            self.skills[meta["name"]] = dict(
                **meta, path=path.resolve().relative_to(ROOT).as_posix(), body=body.strip()
            )

    def list_skills(self):
        return [{k: v for k, v in s.items() if k != "body"} for s in self.skills.values()]

    def get(self, name):
        return self.skills[name]

    def match(self, message, previous="jd-analyzer"):
        text = message.casefold()
        if any(word in text for word in ("投递", "日历", "日程", ".ics", "面试安排")):
            return "app-tracker"
        if any(word in text for word in ("模拟面试", "考考我", "追问", "不会", "答错", "卡壳", "不知道", "不太懂")):
            return "mock-interviewer"
        scores = {name: sum(trigger.casefold() in text for trigger in skill["triggers"])
                  for name, skill in self.skills.items()}
        return max(scores, key=scores.get) if any(scores.values()) else previous
