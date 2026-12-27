# 0006: Find one person with OpenCV on this computer, checked by the user

**Status:** Accepted · 2026-12-27

## Context
Users want only the photos of one person out of an album of hundreds. Face
data is sensitive, and no face matching is always right.

## Decision
Use OpenCV with its YuNet (finding) and SFace (comparing) models, run locally.
Similarity of 0.45 or more is *Found*, 0.33 to 0.45 is *Not sure*, and the
user checks both before downloading. It searches one album for one person: no
names, no saved people, no searching across Facebook.

Measured on LFW (60 people, 3 face photos each, 7 photos to find per person):

| Face width | Found at 0.45 | At 0.33 | Wrong per 1,000 at 0.45 | At 0.33 |
|---|---|---|---|---|
| About 90 px | 99.5% | 100% | 0.09 | 6.6 |
| About 45 px | 98.8% | 100% | 0.08 | 7.5 |
| About 31 px | 94.3% | 97.1% | 0.04 | 5.8 |

## Consequences
- No photo leaves the computer, and it costs nothing to run.
- LFW is mostly clear press photos, largely of Western men. Real albums, side
  views and other groups of people will do worse, hence the review step.
- A group photo has many faces, so more chances for a wrong match.
- The models are a 39 MB download the first time, and OpenCV is a big package.

## Alternatives
- **An online face service:** better, but sends people's faces to a company.
- **InsightFace models:** more accurate, but not free for all uses.
- **The Mac's Photos app:** good and free, but many steps by hand.
