"""Unit tests for the Ricart–Agrawala (1981) discrete-time simulator."""

import unittest

from ricart_agrawala import (
    CSRequest,
    DiscreteSimulator,
    MsgType,
    parse_process_id,
)


class RicartAgrawalaTests(unittest.TestCase):
    def test_concurrent_requests_tie_breaking_and_message_count(self) -> None:
        # P3, P1, P2 all request at t=0 -> P1 < P2 < P3 by process ID tie-breaker
        sim = DiscreteSimulator(num_processes=3, cs_duration=3, msg_delay=1, verbose=False)
        requests = [
            CSRequest(process_id=3, request_time=0),
            CSRequest(process_id=1, request_time=0),
            CSRequest(process_id=2, request_time=0),
        ]
        sim.run(requests)

        entered_pids = [entry[0] for entry in sim.resource.history]
        self.assertEqual(entered_pids, [1, 2, 3])

        # Verify no overlapping CS intervals
        for (_, _, enter_a, exit_a), (_, _, enter_b, exit_b) in zip(
            sim.resource.history, sim.resource.history[1:]
        ):
            self.assertLessEqual(exit_a, enter_b)
            self.assertEqual(exit_a - enter_a, 3)
            self.assertEqual(exit_b - enter_b, 3)

        expected_per_type = len(requests) * (3 - 1)
        self.assertEqual(sim.message_counts[MsgType.REQUEST], expected_per_type)
        self.assertEqual(sim.message_counts[MsgType.REPLY], expected_per_type)

    def test_staggered_requests_and_multiple_from_same_process(self) -> None:
        sim = DiscreteSimulator(num_processes=4, cs_duration=2, msg_delay=1, verbose=False)
        requests = [
            CSRequest(process_id=2, request_time=0),
            CSRequest(process_id=4, request_time=1),
            CSRequest(process_id=1, request_time=2),
            CSRequest(process_id=2, request_time=1),  # queued behind P2's active request
        ]
        sim.run(requests)

        self.assertEqual(len(sim.resource.history), 4)
        expected_per_type = 4 * (4 - 1)
        self.assertEqual(sim.message_counts[MsgType.REQUEST], expected_per_type)
        self.assertEqual(sim.message_counts[MsgType.REPLY], expected_per_type)

    def test_single_process_no_messages(self) -> None:
        sim = DiscreteSimulator(num_processes=1, cs_duration=3, msg_delay=1, verbose=False)
        sim.run([CSRequest(process_id=1, request_time=0), CSRequest(process_id=1, request_time=5)])
        self.assertEqual(len(sim.resource.history), 2)
        self.assertEqual(sim.message_counts[MsgType.REQUEST], 0)
        self.assertEqual(sim.message_counts[MsgType.REPLY], 0)

    def test_parse_process_id(self) -> None:
        self.assertEqual(parse_process_id("P1", 4), 1)
        self.assertEqual(parse_process_id("p4", 4), 4)
        self.assertEqual(parse_process_id("2", 4), 2)
        with self.assertRaises(ValueError):
            parse_process_id("P5", 4)
        with self.assertRaises(ValueError):
            parse_process_id("P0", 4)


if __name__ == "__main__":
    unittest.main()
