.PHONY: backup-key backup-account backup-install backup-second backup-now backup-list backup-restore backup-test backup-fetch backup-news

backup-key:
	bash scripts/backup/key.sh

backup-account:
	bash scripts/backup/account.sh

backup-install:
	bash scripts/backup/install.sh

backup-second:
	bash scripts/backup/second.sh "$(ADMIN)"

backup-now:
	bash scripts/backup/run.sh now

backup-list:
	bash scripts/backup/run.sh list

backup-restore:
	bash scripts/backup/restore.sh "$(DATE)" "$(SAVE)"

backup-test:
	bash scripts/backup/run.sh test newest

backup-fetch:
	bash scripts/backup/run.sh fetch "$(MONTH)"

backup-news:
	bash scripts/backup/run.sh news-test
