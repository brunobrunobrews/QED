## [unclear]

## When you cannot follow a step

"This step is wrong" differs from "I cannot follow this step". A definite error is
reported as usual. When you lose the argument instead (the step may well be correct but
you cannot verify it), one line for it begins with `CANNOT FOLLOW:` and says exactly where
and why. A stronger verifier then repeats this pass, so a step never FAILs only because
you could not follow it.
