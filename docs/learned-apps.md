# Apps FlintAM has learned

Real apps we ran FlintAM on, each on our own test copy. FlintAM tried their API calls, watched what changed and wrote down the rules it found. We then checked by hand whatever looked like a bug.

| App | Calls tried | Named by | What came of it |
|---|---|---|---|
| [Gitea](https://github.com/go-gitea/gitea) 28.5.0 | 2,500 | us | A crash when an issue depends on itself, in a circle, or twice. [Reported](https://github.com/go-gitea/gitea/issues/41012); already fixed in Gitea's newer code. [Read what it learned](https://flintam.com/learned/gitea/) |
| [listmonk](https://github.com/knadh/listmonk) 6.2.0 | 1,323 | us | Making the wrong kind of template the default leaves no default. We noticed it reading FlintAM's rules; FlintAM didn't flag it. [Reported](https://github.com/knadh/listmonk/issues/3440), no answer yet. [Read what it learned](https://flintam.com/learned/listmonk/) |
| [Vikunja](https://github.com/go-vikunja/vikunja) 2.9.1 | 1,461 | us | Nothing to report. A few rules looked like permission holes, and by hand every one was FlintAM's mistake |
| [Kimai](https://github.com/kimai/kimai) 2.76.0 | 2,472 | us | Nothing to report |
| [Redmine](https://github.com/redmine/redmine) 6 | 1,996 | us | Nothing to report |
| [Directus](https://github.com/directus/directus) 12.7.0 | 2,071 | us | Nothing worth reporting. The run stopped early, when Directus began limiting our calls |

FlintAM sometimes mixes up conditions, so a rule here is a lead to check, not a fact about the app. None of these projects is connected with FlintAM.

## Name the next one

[Name an app](https://github.com/spanflux/flintam/issues/new?template=name-an-app.yml), or add a 👍 to one already on [the wish list](https://github.com/spanflux/flintam/issues?q=is%3Aissue+is%3Aopen+label%3Aname-an-app+sort%3Areactions-%2B1-desc). It needs public code and a web API, and has to run in Docker.
