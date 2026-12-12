from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class RepositoryTests(unittest.TestCase):
    def test_json_files_are_valid(self) -> None:
        for path in ROOT.rglob("*.json"):
            with self.subTest(path=path.name):
                json.loads(path.read_text(encoding="utf-8"))

    def test_api_workflows_are_included(self) -> None:
        expected = {
            "Krea2_reference_api.json",
            "Krea2_text_api.json",
            "10sorlabs_dataset_generator.json",
            "10sorlabs_dataset_generator_v2.json",
            "10sorlabs_dataset_tester.json",
            "10sorlabs_image_edit_workflow.json",
            "10sorlabs_image_generator.json",
            "10sorlabs_krea2_image.json",
            "10sorlabs_motion_control.json",
            "KREA_Carousel_builder_v1_ui.json",
        }
        self.assertEqual(expected, {item.name for item in (ROOT / "workflows").glob("*.json")})

    def test_runpod_hub_contract_files_exist(self) -> None:
        self.assertTrue((ROOT / "handler.py").is_file())
        self.assertTrue((ROOT / ".runpod" / "tests.json").is_file())

    def test_required_custom_nodes_are_installed(self) -> None:
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        repositories = (
            "rgthree/rgthree-comfy",
            "blue-pen5805/ComfyUI-krea2-negpip",
            "erosDiffusion/ComfyUI-EulerDiscreteScheduler",
            "harukimix/KreaSeedVarianceEnhancer",
            "Suzie1/ComfyUI_Comfyroll_CustomNodes",
        )
        for repository in repositories:
            with self.subTest(repository=repository):
                self.assertIn(repository, dockerfile)

    def test_no_model_weights_or_secrets_are_committed(self) -> None:
        forbidden_suffixes = {".safetensors", ".ckpt", ".pt", ".pth", ".key", ".pem"}
        committed = [path for path in ROOT.rglob("*") if path.is_file() and path.suffix.lower() in forbidden_suffixes]
        self.assertEqual([], committed)


if __name__ == "__main__":
    unittest.main()
