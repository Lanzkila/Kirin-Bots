import tomllib
import unittest
from pathlib import Path


class DiscordDependencyContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        project_file = Path(__file__).resolve().parents[1] / "pyproject.toml"
        cls.project = tomllib.loads(project_file.read_text(encoding="utf-8"))

    def test_discord_extra_is_pinned_and_does_not_install_voice(self):
        dependencies = self.project["project"]["optional-dependencies"]
        self.assertEqual(dependencies["discord"], ["py-cord==2.8.1", "Pillow>=10.3.0"])
        self.assertFalse(any("[voice]" in item for item in dependencies["discord"]))
        self.assertFalse(any(item.lower().startswith("discord.py") for item in dependencies["discord"]))

    def test_voice_extra_pins_pycord_and_known_good_davey(self):
        dependencies = self.project["project"]["optional-dependencies"]
        self.assertIn("py-cord[voice]==2.8.1", dependencies["voice"])
        self.assertIn("davey==0.1.5", dependencies["voice"])
        self.assertIn("Pillow>=10.3.0", dependencies["voice"])


if __name__ == "__main__":
    unittest.main()
