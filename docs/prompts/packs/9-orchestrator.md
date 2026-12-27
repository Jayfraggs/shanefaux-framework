# 9 Wire it together
Add an "investigator mode" section to SKILL.md:
intake and seal -> blind measure -> witnesses -> lock and reveal -> error budget -> suspects -> theory board and clues -> experiment (optional) -> case file and card.
`investigate/run.py status case/` shows done, blocked and next step. No step is skipped silently.

## End-to-end acceptance
Three synthetic cases run start to finish: clearly true, clearly false, and unanswerable (hidden feet) which must end CANT_TELL.
One real consented photo with a tape-measured answer: report the error honestly.
Red team: try to force a confident wrong verdict with a biased claim, unconfirmed points, a missing reference and a sped-up clip. Report every success as a bug.
Add these cases to the bench. False-confident count must not rise.
