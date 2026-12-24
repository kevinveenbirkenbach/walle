.PHONY: backup-key backup-account backup-install backup-second backup-now backup-list backup-restore backup-test backup-fetch backup-news

backup-key:
	bash scripts/household/backup/key.sh

backup-account:
	bash scripts/household/backup/account.sh

backup-install:
	bash scripts/household/backup/install.sh

backup-second:
	bash scripts/household/backup/second.sh "$(ADMIN)"

backup-now:
	bash scripts/household/backup/run.sh now

backup-list:
	bash scripts/household/backup/run.sh list

backup-restore:
	bash scripts/household/backup/restore.sh "$(DATE)" "$(SAVE)"

backup-test:
	bash scripts/household/backup/run.sh test newest

backup-fetch:
	bash scripts/household/backup/run.sh fetch "$(MONTH)"

backup-news:
	bash scripts/household/backup/run.sh news-test
