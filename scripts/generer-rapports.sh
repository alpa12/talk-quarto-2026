#!/bin/sh
set -eu

cd "$(dirname "$0")/../demos/rapports"
quarto render rapport.qmd -P region:Nord -P version:initiale -o nord-initial.html
quarto render rapport.qmd -P region:Nord -P version:actuelle -o nord.html
quarto render rapport.qmd -P region:Centre -P version:actuelle -o centre.html
quarto render rapport.qmd -P region:Sud -P version:actuelle -o sud.html
