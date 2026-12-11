# A continuous way to shrink the 40-piece grid

[Grid and velocities](vel-40-9-1.json) · [Path parameters](path.json) · [Exact endpoint](path-end.json) · [Standalone checker](pathcheck.py)

Start with every unit cell centered at an integer pair whose four corners fit in radius √(89/2). There are 121 cells. Remove the one centered at (1,1). Cover the other 120 with forty rigid Ls as specified below. The original grid radius is about 6.670832032064.

**There is an explicit continuous motion of those forty Ls that stays feasible, uses strictly less than the original radius at every positive time, and reaches radius at most 6.670458908322.** The endpoint alone beats 6.67082, our conservative comparison with Joost de Winter’s 6.67083+ on [Erich Friedman’s page](https://erich-friedman.github.io/packing/lincir/). The radius need not decrease monotonically along the path. We prove a strict comparison with the starting radius throughout.

## Why look for shared corner velocities?

The published diagram suggested starting near a grid. Many different ways to cover almost the same set of cells have the same radius. What differs is which cells must move together. We chose the grid hole and searched for a new cover and a possible motion together. An initial numerical screen tried symmetry representatives for a single missing cell while treating the other cells as separately movable. The hole at (1,1) admitted promising velocities. We make no uniqueness claim.

Represent the horizontal velocities at a cell’s lower and upper corners by L and H. Represent the vertical velocities at its left and right corners by B and T. All four values are small integers, bounded by nine in magnitude in the successful search. If the cell is rigid, its center velocity and angular velocity are

    v = ((L + H)/2, (B + T)/2)
    ω = L − H = T − B.

The Boolean search uses a variable for each comparison of a velocity with an integer threshold. Ordered comparisons express a useful set of local rules.

* Cover every occupied cell once. If two neighbors belong to one L, require matching velocities on their common edge and equal angular velocities.
* Across an edge contact between pieces, the normal velocity on the far side must be at least the one on the near side at both ends of the edge.
* At a corner contact, preserve separation to first order on at least one of the two axes.
* At all eight limiting outer corners p, require p dotted with its velocity to be strictly negative.

These rules can suggest a shrinkable cover. They do not guarantee a finite motion. A pair that is stationary to first order might overlap at second order. The next check resolves that issue for this example. It uses only integers and rational arithmetic and trusts no solver status.

## An exact finite motion

Read each row of `selected` as x, y, h, k, L, H, B, T. The elbow center starts at A = (x,y). The other cells begin at offsets (h,0) and (0,k). Let E be the matching row of `ends` divided by d. For 0 ≤ u ≤ 1, place the elbow center at

    A + u v/500 + u² (E − A − v/500).

Rotate the whole piece by angle 2 atan(u ω/1000). At u = 0 its linear and angular velocities are the Boolean proposal scaled by 1/500. At u = 1 the center is E. We obtained E by making a small predicted step, keeping those rotation angles fixed while adjusting positions by linear optimization and allowing a small outward correction before rounding. The proof below only uses the saved integers.

Write t = u ω/1000. The rotation matrix uses (1−t²)/(1+t²) and 2t/(1+t²), with strictly positive denominator. Consequently every corner is a rational function of u.

## How to check the whole interval

Run `python3 -IBS pathcheck.py` from the extracted archive or from a folder containing the checker and its three JSON inputs.

1. The checker reconstructs the punctured grid exactly, verifies all first-order conditions and prints the eight radial tests.
2. For every cell corner it clears the positive denominator in 89 − 2 times its squared distance from the origin. The resulting polynomial is nonnegative throughout [0,1] and positive at 1 by the coefficient test below. This proves strict positivity for every 0 < u ≤ 1.
3. Each corner stays within one quarter unit of its initial position in each coordinate, again by polynomial tests. Cells initially at least two units apart in either center coordinate therefore stay separated. The remaining pairs are checked individually.
4. For two moving unit squares with centers c and e, try a signed unit axis a of either square. Write b and f for the two axes of the other square. With a belonging to the first square, separation follows if 2a·(e−c) ≥ 1 + |a·b| + |a·f|. An equality permits touching. Test all four choices of signs inside the two absolute values after clearing the positive denominators. For each pair one moving axis works over the entire interval.
5. Reconstruct the exact final arrangement and squared radius. The general layout checker independently verifies this same endpoint.

For a polynomial with coefficients pᵢ in increasing power order and degree at most m, Bernstein coefficient k on [0,1] is the sum over i ≤ k of pᵢ times binomial(k,i) divided by binomial(m,i). The checker multiplies by m! and requires every result to be nonnegative. The Bernstein basis functions are nonnegative and sum to one. Strict positivity of the last coefficient suffices for strict positivity wherever u > 0. No sampling or tolerance enters this argument.

## How this relates to the final result

This path explains an early improvement. It ends at a different layout from [the final 40-piece result](../layouts/40.json), which allows different groupings. The proof covers the continuous path to the early endpoint only.
