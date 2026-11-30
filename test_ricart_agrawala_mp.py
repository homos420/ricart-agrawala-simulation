"""Unit tests for the multi-process Ricart–Agrawala implementation."""

import os
import unittest

from ricart_agrawala import CSRequest, MsgType
from ricart_agrawala_mp import run_multiprocess_simulation


class RicartAgrawalaMultiProcessTests(unittest.TestCase):
    def test_concurrent_os_processes_mutual_exclusion_and_messages(self) -> None:
        requests = [
            CSRequest(process_id=3, request_time=0),
            CSRequest(process_id=1, request_time=0),
            CSRequest(process_id=2, request_time=0),
        ]
        history, msg_counts, os_pids = run_multiprocess_simulation(
            num_processes=3,
            requests=requests,
            cs_duration=0.1,
            verbose=False,
        )

        # Each node must have its own distinct OS PID, different from the parent PID
        self.assertEqual(len(os_pids), 3)
        self.assertEqual(len(set(os_pids.values())), 3)
        self.assertNotIn(os.getpid(), os_pids.values())

        self.assertEqual(len(history), 3)
        for (_, req_ts, enter_a, exit_a, enter_clk_a, exit_clk_a), (_, _, enter_b, exit_b, _, _) in zip(
            history, history[1:]
        ):
            self.assertLessEqual(exit_a, enter_b)
            self.assertLessEqual(req_ts, enter_clk_a)
            self.assertLessEqual(enter_clk_a, exit_clk_a)

        expected_per_type = len(requests) * (3 - 1)
        self.assertEqual(msg_counts[MsgType.REQUEST], expected_per_type)
        self.assertEqual(msg_counts[MsgType.REPLY], expected_per_type)

    def test_multiple_requests_same_process_and_staggered(self) -> None:
        requests = [
            CSRequest(process_id=1, request_time=0),
            CSRequest(process_id=2, request_time=0),
            CSRequest(process_id=1, request_time=0),
        ]
        history, msg_counts, os_pids = run_multiprocess_simulation(
            num_processes=2,
            requests=requests,
            cs_duration=0.05,
            verbose=False,
        )

        self.assertEqual(len(os_pids), 2)
        self.assertEqual(len(history), 3)
        expected_per_type = len(requests) * (2 - 1)
        self.assertEqual(msg_counts[MsgType.REQUEST], expected_per_type)
        self.assertEqual(msg_counts[MsgType.REPLY], expected_per_type)

    def test_single_process_no_messages(self) -> None:
        history, msg_counts, os_pids = run_multiprocess_simulation(
            num_processes=1,
            requests=[CSRequest(process_id=1, request_time=0)],
            cs_duration=0.05,
            verbose=False,
        )
        self.assertEqual(len(os_pids), 1)
        self.assertEqual(len(history), 1)
        self.assertEqual(msg_counts[MsgType.REQUEST], 0)
        self.assertEqual(msg_counts[MsgType.REPLY], 0)


if __name__ == "__main__":
    unittest.main()
