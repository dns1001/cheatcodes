"""Structural checks for the shipped skills and plugin manifests."""

import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = os.path.join(ROOT, "skills")
MANIFESTS = [
    ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json",
    ".codex-plugin/plugin.json",
    ".cursor-plugin/plugin.json",
]
LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")


def skill_dirs():
    return sorted(d for d in os.listdir(SKILLS) if os.path.isdir(os.path.join(SKILLS, d)))


def frontmatter(text):
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not match:
        return None
    fields = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.startswith(" "):
            fields[key.strip()] = value.strip()
    return fields


class SkillTests(unittest.TestCase):
    def test_frontmatter(self):
        for name in skill_dirs():
            with self.subTest(skill=name):
                self.assertTrue(name.startswith("cc-"))
                with open(os.path.join(SKILLS, name, "SKILL.md"), encoding="utf-8") as handle:
                    fields = frontmatter(handle.read())
                self.assertIsNotNone(fields, "missing frontmatter")
                self.assertEqual(fields.get("name"), name)
                self.assertTrue(0 < len(fields.get("description", "")) <= 1024)

    def test_links_stay_inside_skills(self):
        for name in skill_dirs():
            folder = os.path.join(SKILLS, name)
            for dirpath, _, files in os.walk(folder):
                for file in files:
                    if not file.endswith(".md"):
                        continue
                    path = os.path.join(dirpath, file)
                    with open(path, encoding="utf-8") as handle:
                        targets = LINK.findall(handle.read())
                    for target in targets:
                        if re.match(r"[a-z]+:", target):
                            continue
                        with self.subTest(file=os.path.relpath(path, ROOT), link=target):
                            resolved = os.path.normpath(os.path.join(dirpath, target))
                            self.assertTrue(os.path.exists(resolved), "broken link")
                            self.assertTrue(resolved.startswith(SKILLS + os.sep), "link leaves skills/")
                            if not resolved.startswith(folder + os.sep):
                                sibling = os.path.relpath(resolved, SKILLS).split(os.sep)
                                self.assertEqual(sibling[1:], ["SKILL.md"], "link into a sibling's internals")


class ManifestTests(unittest.TestCase):
    def test_versions_match(self):
        versions = set()
        for rel in MANIFESTS:
            with open(os.path.join(ROOT, rel), encoding="utf-8") as handle:
                data = json.load(handle)
            entries = data.get("plugins", [data])
            versions.update(entry["version"] for entry in entries)
        self.assertEqual(len(versions), 1, versions)


if __name__ == "__main__":
    unittest.main()
