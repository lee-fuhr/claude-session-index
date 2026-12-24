import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from session_index import locations
from session_index.search import format_result

SID = "a5b111c6-dca0-4ee9-b237-74b75baf13cd"


class LocationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.projects = self.root / "claude" / "projects"
        self.projects.mkdir(parents=True)
        patcher = mock.patch.object(
            locations.config, "get_projects_dir", return_value=self.projects)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.clear_caches()
        self.addCleanup(self.clear_caches)

    @staticmethod
    def clear_caches():
        locations._history_paths.cache_clear()
        locations._path_from_disk.cache_clear()

    def session(self, workdir, cwds=None):
        """Session row for `workdir`; writes a transcript when cwds is given."""
        folder = self.projects / locations._encode(str(workdir))
        folder.mkdir(exist_ok=True)
        transcript = folder / f"{SID}.jsonl"
        if cwds is not None:
            transcript.write_text(
                "".join(json.dumps({"cwd": str(c)}) + "\n" for c in cwds))
        return {"session_id": SID, "file_path": str(transcript)}

    def test_resumable_session_gets_a_quoted_cd(self):
        work = self.root / "my app"
        work.mkdir()
        self.assertEqual(locations.location_lines(self.session(work, [work])), [
            f"📁 {work}", f"→ cd '{work}' && claude --resume {SID}"])

    def test_uses_launch_folder_not_a_later_cwd(self):
        work = self.root / "app"
        (work / "sub").mkdir(parents=True)
        lines = locations.location_lines(self.session(work, [work / "sub", work]))
        self.assertEqual(lines[0], f"📁 {work}")

    def test_missing_transcript_uses_history_and_offers_no_resume(self):
        work = self.root / "gone-app"
        (self.projects.parent / "history.jsonl").write_text(
            "not json\n" + json.dumps({"project": str(work)}) + "\n")
        self.assertEqual(locations.location_lines(self.session(work)), [
            f"📁 {work}", "✗ can't resume: transcript no longer on disk"])

    def test_unknown_path_shows_the_raw_folder_name(self):
        session = self.session(self.root / "never-existed")
        folder = Path(session["file_path"]).parent.name
        self.assertEqual(locations.location_lines(session)[0],
                         f"📁 {folder} (exact path unknown)")

    def test_disk_lookup_needs_exactly_one_match(self):
        (self.root / "my-app").mkdir()
        folder = locations._encode(str(self.root / "my-app"))
        self.assertEqual(locations._path_from_disk(folder), str(self.root / "my-app"))
        locations._path_from_disk.cache_clear()
        (self.root / "my_app").mkdir()
        self.assertIsNone(locations._path_from_disk(folder))

    def test_deleted_folder_is_reported(self):
        work = self.root / "deleted"
        lines = locations.location_lines(self.session(work, [work]))
        self.assertEqual(lines[1], "✗ can't resume from here: folder no longer exists")

    def test_search_result_includes_the_path(self):
        work = self.root / "app"
        work.mkdir()
        self.assertIn(f"    📁 {work}\n", format_result(self.session(work, [work])))


if __name__ == "__main__":
    unittest.main()
