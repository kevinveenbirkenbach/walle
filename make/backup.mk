.PHONY: backup-key backup-account backup-install backup-second backup-now backup-list backup-restore backup-test backup-fetch backup-news

backup-account:
	bash scripts/household/backup/account.sh

backup-fetch:
	bash scripts/household/backup/run.sh fetch "$(MONTH)"

backup-install:
	bash scripts/household/backup/install.sh

backup-key:
	bash scripts/household/backup/key.sh

backup-list:
	bash scripts/household/backup/run.sh list

backup-news:
	bash scripts/household/backup/run.sh news-test

backup-now:
	bash scripts/household/backup/run.sh now

backup-restore:
	bash scripts/household/backup/restore.sh "$(DATE)" "$(SAVE)" "$(LINKS)"

backup-second:
	bash scripts/household/backup/second.sh "$(ADMIN)"

backup-test:
	bash scripts/household/backup/run.sh test newest
