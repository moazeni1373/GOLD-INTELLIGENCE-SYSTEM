import unittest
from unittest.mock import patch

from scripts.run_gold_pipeline import run_pipeline


class PipelineGateTests(unittest.TestCase):

    @patch("scripts.run_gold_pipeline.validate_price_observation")
    @patch("scripts.run_gold_pipeline.ingest_price")
    @patch("scripts.run_gold_pipeline.check_ingestion_gate")
    def test_blocked_gate_prevents_provider_call(
        self,
        mock_gate,
        mock_ingest,
        mock_validate,
    ):
        mock_gate.return_value = {
            "decision": "BLOCKED",
            "reason": "NO_APPROVED_SOURCE_POLICY",
            "market_status": None,
            "request_timeout_seconds": None,
        }

        result = run_pipeline()

        self.assertEqual(result["pipeline_status"], "blocked")
        mock_gate.assert_called_once()
        mock_ingest.assert_not_called()
        mock_validate.assert_not_called()
        self.assertIsNone(result["ingestion"])
        self.assertIsNone(result["validation"])


if __name__ == "__main__":
    unittest.main()
