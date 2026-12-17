# Publishing the Moodle plugin

The plugin lives in `plugins/moodle/paygw_veypay` and has no dependency on the rest of
this repository, so it can be published on its own.

Moodle directory rules this follows: GPL v3 or later with the standard header in every
file, repository named `moodle-paygw_veypay`, README, change log, `version.php` with
`release`, `maturity` and `supported`, Privacy API provider, English strings only,
frankenstyle names, only the merchant's own gateway address is contacted, installs
from a ZIP with no extra tools. Check the current directory rules before you submit:
https://moodledev.io/general/community/plugincontribution

Steps:

1. On your computer (Ubuntu/WSL), from this repo root: `scripts/package-moodle.sh repo ../out`. This copies the plugin, including its `.github/workflows/moodle-ci.yml`, to `../out/moodle-paygw_veypay`.
2. On GitHub, as the owner: create an empty public repository named `moodle-paygw_veypay` with issues enabled (the directory needs a public tracker).
3. On your computer: `cd ../out/moodle-paygw_veypay`, then `git init -b main`, `git add -A`, `git commit -m "VEY Pay payment gateway"`, add the remote and push.
4. On GitHub: check that the Actions run (moodle-plugin-ci) is green on Moodle 4.1, 4.5 and 5.2 and fix anything it reports.
5. On your computer: `scripts/package-moodle.sh zip dist` makes `dist/paygw_veypay-<release>.zip` with the top folder `veypay`, which is the layout Moodle needs.
6. Test the ZIP on a development Moodle with debugging set to developer: install it, create a payment account, pay a test invoice on a test gateway.
7. On moodle.org, as the owner: sign in to the plugins directory and use "Register a new plugin". Use the texts in [moodle-listing.md](moodle-listing.md). Give the repository, tracker and documentation URLs and screenshots of the account form and the payment page. Say that a self-hosted VEY Pay gateway is needed and offer reviewers a test gateway and API key.
8. For each release: raise `version` and `release` in `version.php`, add a line to `CHANGES.md`, tag the repository `v<release>`, rebuild the ZIP and upload it.

Before a release also run `grunt amd` in a Moodle checkout (with the plugin installed) and commit the files it writes to `amd/build`, so the compiled JavaScript and its source maps match the source exactly.
