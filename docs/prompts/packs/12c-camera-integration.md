# 12c Camera solver: integration and proof
- Card draws the lines, horizon and the fitted result.
- Skill: choose `tilted` when 2+ lines exist in each horizontal direction; otherwise fall back and say why.
- Cross-check focal length with EXIF when present; disagreement over 20% is a warning.
- Bench `depth` against `tilted` on tilted synthetic cases and on private real photos. Report error and coverage side by side. Make `tilted` the default only if it wins on both.
