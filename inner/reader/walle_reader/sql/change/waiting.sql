select name, reason from change where reason != '' and seen >= ? order by name
