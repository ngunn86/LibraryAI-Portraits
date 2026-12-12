# BLOCKED: C5 (R2-11 part 1) conflicts with two parameters of B4A's builder unit test

`tests/unit/test_b4a_review_edges.py` (B4A's own unit test, not locked, outside C5's Owns) models
"a 2xx whose body isn't JSON" with a plain `ValueError("2xx body isn't JSON")`, in:

- `test_b4a_a_cloud_check_failing_after_sending_is_booked_at_the_estimate[error2]`
- `test_b4a_an_image_call_failing_after_sending_is_not_sent_again[error1]`

C5's locked `test_c5_presend_errors.py` fixes a plain `ValueError` (json.dumps's "Circular
reference detected") as an error before sending (not booked, not retried), and keeps
`json.JSONDecodeError` as the 2xx-without-JSON case (booked, retried). The real client raises
`json.JSONDecodeError` there (`net/client.py`, `Response.json` is `json.loads`), so the two
parameters model the case with the wrong type.

Proposed ruling: in both parameter lists, replace `ValueError("2xx body isn't JSON")` with
`json.JSONDecodeError("Expecting value", "<html>busy</html>", 0)` (and `import json`). No
product change; with it, all 342 tests of C5, F-17/18/19/21/43/55/57, B4A and B4C pass.
