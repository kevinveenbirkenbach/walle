import unittest

from phone import has_phone

WRITTEN = (
    *(
        "0170 123 4567",
        "0170 1234567",
        "0170-123-4567",
        "0170/1234567",
        "0170.123.4567",
    ),
    *(
        "030 123 45 67",
        "(030) 1234567",
        "(0 30) 123 45 67",
        "0 30 / 12 34 56",
        "030 12345",
    ),
    *("0 30/123456", "(0)170 1234567", "0170 \u2013 123 4567", "0170\u22121234567"),
    *(
        "+49 170 1234567",
        "+49 (0)170 123 45 67",
        "(+49) 170 1234567",
        "+49.170.1234567",
    ),
    *(
        "+49 (0) - 170 1234567",
        "+49 / (30) 1234567",
        "+49 170    1234567",
        "+491701234567",
    ),
    *("0049 170 123 45 67", "00 49 170 1234567", "49 170 1234567", "44 7700 900123"),
    *("+44 7700 900123", "+44 - (20) 7946 0958", "020 7946 0958", "07700 900123"),
    *(
        "555-123-4567",
        "(555) 123-4567",
        "(555)123-4567",
        "1 (555)123-4567",
        "555 123 4567",
    ),
    *(
        "1.800.555.0199",
        "555\u2010123\u20104567",
        "555\u2013123\u20134567",
        "+1 555 123 4567",
    ),
    *(
        "01 23 45 67 89",
        "06.12.34.56.78",
        "06/12/34/56/78",
        "06\u201012\u201034\u201056\u201078",
    ),
    *("(0)6 12 34 56 78", "(06) 12 34 56 78", "0 800 123 456", "0 892 12 34 56"),
)
ORDINARY = (
    "On 01.02.2026 and on 2026-02-01 03:00 the lamp slept",
    "From 22/12/2026 to 05-01-2027 it was calm",
    "On 03.02.26 14.30 the lamp slept from 03.15 - 04.30",
    "Version 0.19.0 took 0.125 seconds of 1,200 and 0.12345678 more",
    "Of 850 to 1300 words 100 200 300 were short",
    "The check 0300 UTC, job 0042, had 007 tries",
    "It ended with job 0142. 2026 was calm",
    "It ended with job 0178. 2026 was calm",
    "In 1984, 1999 and 2026 it had 12 000 000 lights",
    "The snapshot 2026-02-01-03-00-12 worked",
    "The snapshot of 2026-02-01 03-00-12 worked, also 2026-02-01 03.15.00",
    "The snapshot walle-2026-02-01-03-00-12 worked, also walle-20260201-0300",
    "The job ran from 0300 - 0330 UTC, from 0400-0415 and 0800\u20131700",
    "The check ran at 0310 (0410 local)",
    "The commits 0567904, 0456789a and 04567891 were made",
    "At 0330 512 files were copied",
    "Job 0142 (312 seconds) and job 0142 (2026-02-01) ended well",
    "Weeks 01-07 08-14 15-21 were calm",
    "Weeks 0 01-07 08-14 15-21 were calm",
    "It read 100 200 3000 lines",
    "The meter went from 000 123 4567 up",
    "The lines 12 34 5678 were long",
    "The database grew by +1.250.000 bytes",
    "The change had +1250 / -310, +12500 / -3450 and +12500 -3450 lines",
)


class PhoneTest(unittest.TestCase):
    def test_usual_ways_to_write_a_phone_number_are_found(self):
        for number in WRITTEN:
            for line in (
                number,
                f"call {number}.",
                f"Tel.{number}",
                f"tel:{number}, in the evening",
                f"_{number}_",
                f"On 2026-02-01 {number} rang",
                f"In 2026 {number} rang 12 times",
            ):
                with self.subTest(line=line):
                    self.assertTrue(has_phone(line))

    def test_ordinary_numbers_are_no_phone_numbers(self):
        for line in ORDINARY:
            with self.subTest(line=line):
                self.assertFalse(has_phone(line))


if __name__ == "__main__":
    unittest.main()
