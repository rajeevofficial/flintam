#!/bin/sh
# Put Kimai back to the seed made by setup.sh: reload the database dump.
docker exec kdb sh -c 'mariadb -uroot -proot-local -e "drop database kimai; create database kimai" && mariadb -uroot -proot-local kimai < /seed.sql'
