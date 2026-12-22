from walle_selfcare.pi.heat import HOT, TOO_HOT, WARM

WOULD = {
    WARM: "I am hot: {} degrees. I would take a rest now",
    HOT: "I am very hot: {} degrees. I would pause my heavy containers now",
    TOO_HOT: "I am too hot: {} degrees. I would switch myself off now",
}

BRING_BACK = (
    "To bring me back: let me cool down, press the button on my computer,"
    " then run make unlock and type the disk passphrase."
)
NUMB = (
    "I cannot feel my temperature any more, so I cannot protect myself from heat."
    " Next step: run make why, then restart me."
)
VOLTAGE = (
    "I get too little voltage. Next step: give me the official 27 W USB-C power supply"
    " of the Raspberry Pi 5 (5.1 V, 5 A) and its own cable."
)
DISK_ILL = (
    "My disk counted errors. Next step: save my data now, then run make diagnose-io."
)
ROUTER = "I am fine, the router is not. Next step: restart the router."
SECOND = (
    "The second machine does not take my sign of life, so nobody notices if I fall silent."
    " Next step: look whether that machine is on."
)
WATCHER = (
    "I am alive, but my watcher stands still, so nobody looks after my heat."
    " Next step: run make setup-selfcare."
)
HELLO = "Hello, I look after myself from now on. This is only a test message."


def heat(step, degrees, acts, resting):
    """Args:
        step: the step that just began.
        degrees: temperature now.
        acts: False while he only warns.
        resting: containers he paused.

    Returns:
        The message of that step.
    """
    if not acts:
        return (
            f"{WOULD[step].format(degrees)}, but I only warn for now."
            " Next step: give me air."
        )
    if step == WARM:
        return (
            f"I am hot, I take a rest: {degrees} degrees."
            " I start nothing new and put my local AI models away."
        )
    if step == HOT:
        done = (
            f"I paused {', '.join(resting)}." if resting else "I could pause nothing."
        )
        return f"I am very hot: {degrees} degrees. {done} Next step: give me air."
    return (
        f"I am too hot: {degrees} degrees. I save my work and switch myself off now."
        f" {BRING_BACK}"
    )


def fan(degrees):
    """Args:
        degrees: temperature now.

    Returns:
        The message about a fan that stands still.
    """
    return (
        f"My fan stands still although I am at {degrees} degrees."
        " Next step: look whether something blocks it and whether its plug sits."
    )


def memory(free):
    """Args:
        free: percent of free memory.

    Returns:
        The message about little memory.
    """
    return (
        f"Only {free} percent of my memory is free."
        " Next step: run make diagnose-containers and stop what you do not need."
    )


def disk(used):
    """Args:
        used: percent of the fullest filesystem.

    Returns:
        The message about a full disk.
    """
    return f"My disk is {used} percent full. Next step: run make diagnose-disk."


def ill(name, tries, acts):
    """Args:
        name: container.
        tries: number of restarts.
        acts: False while he only warns.

    Returns:
        The message about a container that stays ill.
    """
    if not acts:
        did = "I would have restarted it, but I only warn for now."
    else:
        did = f"I restarted it {tries} times and it did not help."
    return f"{name} is ill. {did} Next step: run make diagnose-containers."
