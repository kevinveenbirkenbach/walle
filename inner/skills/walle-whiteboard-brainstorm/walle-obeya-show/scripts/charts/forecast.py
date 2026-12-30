import statistics
from dataclasses import dataclass

FEWEST = 3


@dataclass(frozen=True)
class Done:
    """
    Args:
        finished: When the job ended, in seconds.
        submitted: When it was handed over, or None when nobody wrote it down.
        pictures: How many pictures it drew.
    """

    finished: float
    submitted: float | None
    pictures: int


def rates(done, smallest, recent):
    """
    Args:
        done: The finished jobs of one machine that works on one job at a time.
        smallest: Jobs with fewer pictures are left out, because their time is mostly the start of the program.
        recent: How many of the newest measurements count.

    Returns:
        Pictures per second of each job. Its clock starts when it was handed over or when the job before it ended,
        whichever is later, so waiting in the queue does not count as drawing.
    """
    found, before = [], 0.0
    for job in sorted(done, key=lambda each: (each.finished, each.pictures)):
        if job.submitted is not None and job.pictures >= smallest:
            seconds = job.finished - max(job.submitted, before)
            if seconds > 0:
                found.append(job.pictures / seconds)
        before = job.finished
    return found[-recent:]


def busy_periods(done):
    timed = [job for job in done if job.submitted is not None and job.submitted < job.finished]
    period = None
    for job in sorted(timed, key=lambda each: each.submitted):
        if period is not None and job.submitted < period.finished:
            end = max(period.finished, job.finished)
            period = Done(end, period.submitted, period.pictures + job.pictures)
        else:
            if period is not None:
                yield period
            period = job
    if period is not None:
        yield period


def station_rates(done, smallest, recent, since):
    periods = [period for period in busy_periods(done) if period.submitted >= since]
    return rates(periods, smallest, recent)


def speed(measured):
    """
    Args:
        measured: The rates of the finished jobs.

    Returns:
        The lower and the upper quartile, so one stuck or one lucky job does not move the range. None when there are
        too few measurements for a forecast.
    """
    if len(measured) < FEWEST:
        return None
    low, _, high = statistics.quantiles(measured, n=4, method="inclusive")
    return low, high


def window(anchor, own, queued, pace):
    """
    Args:
        anchor: The last sign of life, in seconds. Never the present, or a machine that stands still would look on time.
        own: The pictures of this job.
        queued: The pictures of all open jobs of this machine, because their order is not known.
        pace: The slow and the fast rate.

    Returns:
        The earliest and the latest end: first in line at the fast rate, last in line at the slow rate.
    """
    slow, fast = pace
    return anchor + own / fast, anchor + queued / slow


def floor(moment, step):
    return moment // step * step


def ceil(moment, step):
    return -(-moment // step) * step
