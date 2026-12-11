# Packing Ls in smaller circles

I found 24 arrangements that fit in smaller circles than the radii printed on [Erich Friedman’s L’s in Circles page](https://erich-friedman.github.io/packing/lincir/) on December 11, 2026. Each piece is three unit squares joined in an L. Pieces can turn freely and touch, but cannot overlap.

**46 pieces fit at radius 7.111065273171.** The table lists 7.15891+ for Joost de Winter. That saves about 0.668% in radius, or 1.33% in area. These are candidate improvements. The checks establish that the layouts fit. Priority, acceptance by the curator and the smallest possible radius are separate questions.

[Interactive essay](https://packing-ls.vercel.app/) · [Two-page report](report.pdf) · [All 24 comparisons](results.csv) · [Exact layouts](layouts/) · [Circle retry experiment](experiment/)

![The 46-piece layout, with the listed and new radii](example.png)

## Check the results

Use Python 3.12. These checks run offline with only the standard library.

```sh
git clone https://github.com/grp06/packing-records.git
cd packing-records
python3 -BS run.py verify
python3 -BS circles.py
python3 -BS -m unittest
```

The first command after setup checks 24 layouts and 17,654 pairs of Ls. Two implementations built for this project independently compute the exact squared radius. [One](lab/spin_check.py) splits an L into two bars sharing the elbow. [The other](lab/integer_check.py) uses three unit squares. Each tests separation and the distance to the outer corners. Touching counts as valid. Even an overlap of one part in 10²⁰ fails a test.

## Run a search from scratch

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python run.py search 40 --rounds 1 --out my-run
```

The default search reads no saved coordinates. It fits rows of squares into a circle, covers the squares with Ls, then tries to shrink the circle by changing groups and moving pieces together. Each round compares two search recipes on the same parent. Observations from one round help choose the next pair. Use a new output folder for each run. The program writes each trial and the best exact coordinates to that folder.

With seed 1 on an Apple silicon Mac, I saw **6.675002926030 → 6.669299795136** in the first round. That beat the printed 6.67083+ for 40 Ls. My best result after further work is **6.647972175255**. A single fresh run is unlikely to recover the best coordinates. Individual rounds can take minutes. Sizes 24–50 are supported. If the bounded initial search fails, try another seed.

```sh
python run.py search 40 --seed 2 --rounds 5 --resume my-run/best.json --out next-run
python run.py replay 40
python run.py replay all
```

Resume loads a layout and starts a fresh policy. Replay uses saved parents and decisions to reproduce the final numerical step for 21 sizes. All 21 matched the saved coordinates on Python 3.12.13 with the pinned packages. Size 50 uses a saved one-stage prefix. Sizes 26, 33 and 34 have final coordinates only. A replay can differ across solver builds and hardware. The exact checks are independent of those differences. This release contains the search code and selected evidence, without the private scheduler, experiment database or complete training history.

## Where the layouts came from

The longer search combined fresh starts, results of earlier runs and refinements of published designs. For example, I reconstructed starts from the diagrams credited to Yanis Gomes for 25, 27, 30, 37 and 44 pieces and Joost de Winter for 45. I estimated placements, regrouped cells and optimized the geometry. That work builds on theirs. The printed numbers are the comparisons, since I don’t know the precise coordinates behind each original image. The public search from an empty circle and the saved replays answer different questions.

## How to read a layout

Each row in `layouts/N.json` is `[X, Y, h, k, t]`. The elbow square is centered at (X/d, Y/d). Add two unit squares with center offsets (h, 0) and (0, k). Rotate all three squares about the elbow by 2 atan(t). The rational cosine and sine are (1−t²)/(1+t²) and 2t/(1+t²), so the verifier never rounds an angle. The container is a circle centered at the origin. The fields `m` and `rotation` are zero for these files.

In [results.csv](results.csv), the exact radius is the positive square root of `squared_radius`. Both decimal radii round **up**. The percentage uses the printed digits and the twelve-place upper bound. The final three fields identify the originating experiment, branch and stage when available. I excluded 24 Ls because I could not distinguish that result from Yanis Gomes’s layout. I’m making no claim for 29 or 31.

For an early 40-piece layout you can check every instant of a [continuous motion](motion/), including the gaps between sampled positions.

```sh
(cd motion && python3 -IBS pathcheck.py)
```

## Check the comparison

The contributor names and displayed radii come from [Friedman’s table](https://erich-friedman.github.io/packing/lincir/). I read the printed counts since the website used 48.gif for both 48 and 49. I also compared against larger layouts after removing pieces and the [JetPacker table](https://jetpacker.fredfunk.tech/api/packings?inner=l&container=c&limit=5000). Neither check rules out unpublished or newer work.

```sh
curl -fsSL https://erich-friedman.github.io/packing/lincir/ -o lincir.html
python3 -BS run.py verify --table lincir.html
```

The optional comparison checks names and values against the downloaded page and reports a changed source hash. A later edit to the page may change the result. The offline proof of fit remains checkable.

## Run the interactive essay

Use Node.js 22 or later. The build reads the saved layouts, exact motion and timed batches directly. It needs no package install or live service.

```sh
node site/build.mjs
node site/check.mjs
python3 -m http.server 8000 --bind 127.0.0.1 --directory dist
```

Open [localhost:8000](http://localhost:8000). The site uses Newsreader, DM Sans and IBM Plex Mono, bundled with their [open font licenses](site/fonts/).

George Pickett · December 11, 2026
