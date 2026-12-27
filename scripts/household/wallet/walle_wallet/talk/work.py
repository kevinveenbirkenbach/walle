class Work:
    """Args:
        purse: the wallets.
        book: the book with all payments and donations.
        report: tells the owner.
        steps: the steps of the practice.
    """

    def __init__(self, purse, book, report, steps):
        self.purse = purse
        self.settings = purse.settings
        self.book = book
        self.report = report
        self.steps = steps
