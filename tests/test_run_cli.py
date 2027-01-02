from __future__ import annotations

from pathlib import Path
import unittest

from benchmark.run import _parse_model_path, _trajectory_path


class ModelPathParsingTests(unittest.TestCase):
    def test_local_gguf_path_is_reduced_to_file_name(self) -> None:
        name, quant = _parse_model_path(
            "/home/user/models/Qwen3.5-0.8B-GGUF/Qwen3.5-0.8B-Q4_K_M.gguf"
        )
        self.assertEqual((name, quant), ("Qwen3.5-0.8B", "Q4_K_M"))

    def test_remote_name_without_quant(self) -> None:
        self.assertEqual(
            _parse_model_path("tiny-model"), ("tiny-model", "unknown")
        )

    def test_trajectory_path_stays_under_requested_directory(self) -> None:
        name, quant = _parse_model_path(
            "/home/user/models/Qwen3.5-0.8B-GGUF/Qwen3.5-0.8B-Q4_K_M.gguf"
        )
        path = _trajectory_path(
            trajectory_dir=Path("/tmp/traj"),
            model_name=name,
            quant=quant,
            version="v1",
            scenario_id="CPU-001",
            temperature=0.0,
        )
        self.assertTrue(str(path).startswith("/tmp/traj/"))
        self.assertEqual(
            path,
            Path("/tmp/traj/Qwen3.5-0.8B/Q4_K_M/v1/CPU-001/t0_0.json"),
        )


if __name__ == "__main__":
    unittest.main()
