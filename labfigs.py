import base64
import colorsys
import json
import os
import re
import shutil
import sys
import tempfile
import warnings
from enum import StrEnum
from functools import partial
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import seaborn as sns
from matplotlib.animation import Animation, FFMpegWriter, FuncAnimation
from matplotlib.cm import ScalarMappable
from matplotlib.collections import LineCollection, QuadMesh
from matplotlib.container import ErrorbarContainer
from matplotlib.colors import LinearSegmentedColormap, ListedColormap, Normalize, get_named_colors_mapping, is_color_like, rgb_to_hsv, to_hex, to_rgb
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import ConnectionPatch, Polygon, Rectangle
from matplotlib.text import Text
from matplotlib.ticker import FixedFormatter, FuncFormatter, LogLocator, MaxNLocator, NullLocator
from matplotlib.transforms import offset_copy

from labfigs_combos import COMBOS, KINDS

class Colour(StrEnum):
    CRIMSON = "crimson"
    TEAL = "lightseagreen"
    BLUE, ORANGE, GREEN, PURPLE, BROWN, SAND = (COMBOS["seaborn_deep"][i] for i in (0, 1, 2, 4, 5, 8))


class Style(StrEnum):
    BAND = "band"
    DRAWS = "draws"
    GRADIENT = "gradient"


class Ramp(StrEnum):
    HEAT, SUNSET, CRIMSON, TEAL, BLUES, VIRIDIS, MAGMA = "heat", "sunset", "crimson", "teal", "blues", "viridis", "magma"
    PLASMA, CIVIDIS, ROCKET, MAKO, FLARE, CREST, YLGNBU = "plasma", "cividis", "rocket", "mako", "flare", "crest", "ylgnbu"
    PASTEL, ORCHID = "pastel", "orchid"


CRIMSON, TEAL = Colour.CRIMSON, Colour.TEAL
# points matplotlib's "teal" at the house teal, so the name is one colour as a line and as a ramp
get_named_colors_mapping()["teal"] = to_hex(TEAL)
REFERENCE = "0.55"
TRUE = "black"
CYCLE = list(Colour)
HEAT = LinearSegmentedColormap.from_list(
    "heat", ["#E2E6BD", "#F1DE81", "#F6C971", "#EEAB65", "#DA8459", "#B9534C", "#8E063B"])
DIVERGING = LinearSegmentedColormap.from_list("diverging", [TEAL, "white", CRIMSON])
# holds the lowest tenth flat so a surface's floor reads as one colour and only the peaks glow
SUNSET = LinearSegmentedColormap.from_list("sunset", list(zip(
    [0, 0.1, 0.28, 0.46, 0.64, 0.82, 1], ["#2d0b4e", "#2d0b4e", "#a11477", "#c1246b", "#e13661", "#fd4c55", "#ff6f4b"])))
NIGHT = {"centre": "#12302f", "edge": "#071414", "ink": "#f2f2f0", "grid": "#2c4a48"}
def tint(colour):
    return LinearSegmentedColormap.from_list(str(colour), ["white", colour, "black"]), 0.9, 0.2


# pairs each colormap with the stretch (dark end, light end) that still reads as a line on white
STRETCH = {
    "Blues": (1.0, 0.35), "viridis": (0.0, 0.95), "magma": (0.15, 0.85), "plasma": (0.0, 0.9), "cividis": (0.0, 0.95),
    "rocket": (0.15, 0.85), "mako": (0.15, 0.85), "flare": (1.0, 0.0), "crest": (1.0, 0.0), "YlGnBu": (1.0, 0.3),
}
PASTEL = LinearSegmentedColormap.from_list("pastel", ["#E58FB4", "#C7A8E6", "#A6C8EA", "#A3DFC0"])
ORCHID = LinearSegmentedColormap.from_list("orchid", ["#FBEFF4", "#EBA3C4", "#D6447F", "#8E1253", "#3E0826"])
RAMPS = {"crimson": tint(CRIMSON), "teal": tint(TEAL), "heat": (HEAT, 1.0, 0.4), "sunset": (SUNSET, 0.0, 1.0), "pastel": (PASTEL, 0.0, 1.0), "orchid": (ORCHID, 1.0, 0.1)} | {name.lower(): (plt.get_cmap(name), *ends) for name, ends in STRETCH.items()}
TEXT_WIDTH = 6.5
SPINE_OFFSET = 5
NARROW = 1.4
FLAT = 0.5
ROOMY = 5.0
ACROSS = 3


def use(tex=None, font_size=10, series=CYCLE, font="serif", dark=False):
    if tex is None:
        tex = font == "serif" and shutil.which("latex") is not None
    # puts figures back under the cell after an imported script has called matplotlib.use("Agg")
    if "inline" in os.environ.get("MPLBACKEND", "") and plt.get_backend().lower() == "agg":
        from IPython import get_ipython
        from IPython.core.pylabtools import activate_matplotlib
        from matplotlib_inline.backend_inline import configure_inline_support
        if get_ipython():
            activate_matplotlib(os.environ["MPLBACKEND"])
            configure_inline_support(get_ipython(), os.environ["MPLBACKEND"])
    # clears earlier settings, so a notebook cell re-run after a dark figure comes out light
    plt.rcdefaults()
    sns.set_style("ticks")
    if dark:
        ink = dict.fromkeys(("text.color", "axes.labelcolor", "axes.edgecolor", "xtick.color", "ytick.color"), NIGHT["ink"])
        plt.rcParams.update(ink | {
            "figure.facecolor": NIGHT["edge"], "savefig.facecolor": NIGHT["edge"], "axes.facecolor": "none",
            "grid.color": NIGHT["grid"]})
    plt.rcParams.update({
        "text.usetex": tex,
        "axes.prop_cycle": plt.cycler(color=COMBOS[series] if isinstance(series, str) else series),
        "font.family": {"mono": "monospace"}.get(font, font),
        "font.monospace": ["Courier New", "Courier", "Computer Modern Typewriter"],
        "font.serif": ["CMU Serif", "Latin Modern Roman", "DejaVu Serif"],
        "mathtext.fontset": "cm",
        "font.size": font_size,
        "axes.labelsize": font_size,
        "axes.titlesize": font_size,
        "xtick.labelsize": font_size,
        "ytick.labelsize": font_size,
        "legend.fontsize": font_size,
        "lines.linewidth": 0.8,
        "patch.linewidth": 0.5,
        "axes.linewidth": 0.6,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "figure.constrained_layout.use": True,
        "figure.dpi": 150,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
    })
    if "inline" in plt.get_backend():
        from matplotlib_inline.backend_inline import set_matplotlib_formats
        # stores a PNG beside the SVG, for viewers that refuse SVG outputs (GitHub, an untrusted JupyterLab notebook)
        set_matplotlib_formats("svg", "png")


def subplots(nrows=1, ncols=1, width=TEXT_WIDTH, aspect=None, n=None, **kw):
    # keeps panels from going flat as columns are added
    aspect = aspect or 0.62 * max(ncols, 3) / 3
    figsize = (width, nrows * (width / ncols) * aspect)
    if n is None:
        fig, axes = plt.subplots(nrows, ncols, figsize=figsize, **kw)
        backdrop(fig)
        fig.panel_aspect = aspect
        return fig, axes
    fig = plt.figure(figsize=figsize, **kw)
    backdrop(fig)
    fig.panel_aspect = aspect
    grid = fig.add_gridspec(nrows, 2 * ncols)
    indent = nrows * ncols - n
    spots = [(i // ncols, 2 * (i % ncols) + indent * (i // ncols == nrows - 1)) for i in range(n)]
    return fig, np.array([fig.add_subplot(grid[row, col:col + 2]) for row, col in spots])


def cases(names, quantities, sharey=False, aspect=None, **kw):
    """Makes one panel per case and quantity, indexed [case, quantity]: cases side by side up to ACROSS, stacked as rows beyond."""
    if len(names) > ACROSS:
        fig, axes = subplots(len(names), len(quantities), aspect=aspect or 0.36, sharex="col", sharey="col" if sharey else False, squeeze=False, **kw)
        across, down = quantities, names
    else:
        fig, grid = subplots(len(quantities), len(names), aspect=aspect or 0.8, sharey="row" if sharey else False, squeeze=False, **kw)
        axes, across, down = grid.T, names, quantities
    for ax, label in zip(fig.axes[:len(across)], across):
        ax.set_title(label)
    for ax, label in zip(fig.axes[::len(across)], down):
        ax.set_ylabel(label)
    return fig, axes


def is_dark():
    return plt.rcParams["figure.facecolor"] == NIGHT["edge"]


def backdrop(fig):
    if not is_dark():
        return
    y, x = np.mgrid[-1:1:300j, -1:1:400j]
    glow = LinearSegmentedColormap.from_list("", [NIGHT["centre"], NIGHT["edge"]])
    ax = fig.add_axes([0, 0, 1, 1], zorder=-10)
    ax.imshow(np.hypot(x, y), cmap=glow, vmin=0, vmax=2 ** 0.5, extent=(0, 1, 0, 1), aspect="auto")
    ax.axis("off")


def darker(color, by=0.7):
    return tuple(by * channel for channel in to_rgb(color))


def deeper(color, step=0.06):
    hue, lightness, saturation = colorsys.rgb_to_hls(*to_rgb(color))
    return colorsys.hls_to_rgb(hue, max(lightness - step, 0), saturation)


def low_to_high(ramp):
    cmap, dark, light = shades(ramp)
    return cmap if (dark > light) != is_dark() else cmap.reversed()


def shades(name):
    if isinstance(name, str) and name in RAMPS:
        return RAMPS[name]
    if is_color_like(name):
        return tint(name)
    if isinstance(name, (str, int)):
        # orders a set of separate colours dark to light, so it shades like a ramp
        name = sorted(COMBOS[name], key=luma) if discrete(name) else COMBOS[name]
    ends = (0.0, 1.0) if luma(name[0]) < luma(name[-1]) else (1.0, 0.0)
    return LinearSegmentedColormap.from_list("", name), *ends


def discrete(name):
    """Tells a set of separate colours (a list, a Wada number, a series scheme) from a ramp or a single colour."""
    return not is_color_like(name) and (not isinstance(name, str) or name in KINDS["categorical"])


def luma(color):
    return np.dot(to_rgb(color), [0.299, 0.587, 0.114])


def hue_arc(colours):
    hsv = rgb_to_hsv([to_rgb(colour) for colour in colours])
    # leaves greys and near-blacks out, since their hue is noise and a neutral goes with anything
    hues = np.sort(360 * hsv[(hsv[:, 1] > 0.1) & (hsv[:, 2] > 0.15), 0])
    return 0.0 if len(hues) < 2 else 360 - np.diff(np.append(hues, hues[0] + 360)).max()


def vividness(colours):
    return np.ptp([to_rgb(colour) for colour in colours], axis=1).max()


def kind_of(key):
    named = next((kind for kind, names in KINDS.items() if key in names), "sequential")
    return named if isinstance(key, str) else "combination"


def combos(size=None, vivid=1.0, arc=(0, 360), kind=None):
    return {
        key: colours for key, colours in COMBOS.items()
        if size in (None, len(colours)) and vividness(colours) <= vivid and arc[0] <= hue_arc(colours) <= arc[1]
        and kind in (None, kind_of(key))}


def swatches(ax, sets):
    for row, colours in enumerate(sets.values()):
        n = len(colours)
        # edges a long set in its own colours, so a gradient shows no seams or stripes
        ax.barh(row, np.full(n, 1 / n), left=np.arange(n) / n, height=0.8, color=colours, edgecolor="0.85" if n < 20 else colours, lw=0.3)
    ax.set(yticks=range(len(sets)), yticklabels=[str(key).replace("_", " ") for key in sets], xticks=[])
    ax.set(xlim=(0, 1), ylim=(len(sets) - 0.4, -0.6))
    ax.tick_params(length=0)
    # blanks the spines instead of hiding them, since the trim in save would show hidden ones again
    ax.spines[:].set_color("none")


def ramp(n, name="heat"):
    cmap, dark, light = shades(name)
    return cmap(np.linspace(dark, light, n))


def steps(name, n=3):
    """Gives n colours from the centre out: a colour set's own colours, darkest first, or a ramp's run from a third in."""
    cmap, dark, light = shades(name)
    own = len(COMBOS[name] if isinstance(name, (str, int)) else name) if discrete(name) else 0
    # lands on a set's own colours when it has enough of them, and blends between them when it has too few
    stops = np.linspace(0, own - 1, n).astype(int) / (own - 1) if own >= n > 1 else np.linspace(0 if own else 1 / n, 1, n)
    return cmap(dark + (light - dark) * stops)


def quantiles(samples, level=0.95):
    tail = (1 - level) / 2
    return np.nanquantile(samples, [tail, 0.5, 1 - tail], axis=0)


def band(ax, x, samples, level=0.95, color=CRIMSON, alpha=0.5, **kw):
    lo, _, hi = quantiles(samples, level)
    return ax.fill_between(x, lo, hi, color=color, alpha=alpha, **kw)


def spread(q, level):
    """Takes lo, mid, hi as given, or works them out from one array of draws."""
    return [np.atleast_1d(v) for v in (q if len(q) == 3 else quantiles(*q, level))]


def ribbon(ax, x, *q, color=None, alpha=0.25, level=0.95, **kw):
    lo, mid, hi = spread(q, level)
    line, = ax.plot(x, mid, color=color, **kw)
    ax.fill_between(x, lo, hi, color=line.get_color(), alpha=alpha, lw=0)
    return line


def points(ax, x, y, color=CRIMSON, **kw):
    return ax.scatter(x, y, s=22, facecolor=color, edgecolor=darker(color), lw=0.75, zorder=3, **kw)


def data(ax, x, y, color=TRUE, **kw):
    return ax.plot(x, y, "o", color=color, ms=2.5, zorder=3, **kw)


DOT_SIZE = 1.6
TRACE_DOT_SIZE = 2.6
DOT_KEYS = {"mfc", "markerfacecolor", "mec", "markeredgecolor"}


def darker_dots(line, kw):
    if not DOT_KEYS & kw.keys():
        dot = deeper(line.get_color())
        line.set(markerfacecolor=dot, markeredgecolor=dot)
    return line


def trace(ax, x, y, **kw):
    return darker_dots(ax.plot(x, y, **{"marker": "o", "ms": TRACE_DOT_SIZE, **kw})[0], kw)


def dodge(n, width=7):
    return (np.arange(n) - (n - 1) / 2) * width


INTERVAL_DASHES = ("-", (0, (4, 2)), (0, (1, 1.5)))


def intervals(ax, x, *q, shift=0.0, connect=False, level=0.95, **kw):
    lo, mid, hi = spread(q, level)
    # shifts in points, so one dodge works on any axis, numeric or log
    drawn_before = sum(isinstance(c, ErrorbarContainer) for c in ax.containers)
    style = {"ms": DOT_SIZE, "elinewidth": 1.2, "capsize": 2, "capthick": 0.8, "ls": INTERVAL_DASHES[drawn_before % len(INTERVAL_DASHES)], **kw}
    dashes = style.pop("ls")
    bars = ax.errorbar(x, mid, [mid - lo, hi - mid], fmt="o-" if connect else "o", **style)
    bars[2][0].set_linestyle(dashes)
    darker_dots(bars[0], kw)
    frame = Rectangle((0, 0), 1, 1, transform=offset_copy(ax.transAxes, ax.figure, x=shift, units="points"))
    for artist in (bars[0], *bars[1], *bars[2]):
        artist.set_transform(offset_copy(ax.transData, ax.figure, x=shift, units="points"))
        # clips to the panel moved by the same shift, so a dodged interval at the first or last position is not cut off
        artist.set_clip_path(frame)
    return bars


def marks(ax, x, y, **kw):
    drawn = ax.plot(x, y, **{"ls": "", "marker": "_", "ms": 16, "mew": 1, "color": TRUE, "zorder": 3, **kw})
    # clips to the panel's height only, so a mark at the first or last position keeps both halves
    drawn[0].set_clip_path(Rectangle((-0.5, 0), 2, 1, transform=ax.transAxes))
    return drawn


def truth(ax, *at, vertical=False, **kw):
    """Draws the truth above bands and lines: a solid curve from x and y, or a dashed level from one value."""
    kw = {"color": TRUE, "label": "True", "zorder": 2.5, **kw}
    if len(at) == 2:
        return ax.plot(*at, **kw)[0]
    return (ax.axvline if vertical else ax.axhline)(*at, **{"ls": "--", **kw})


def reference(ax, *at, **kw):
    """Draws a reference curve or level (a noise floor, a baseline) in grey dashes under the data."""
    return truth(ax, *at, **{"color": REFERENCE, "ls": "--", "label": None, "zorder": 1.5, **kw})


def compare(ax, names, samples, true=None, level=0.95, **kw):
    """Draws one interval per case and method on a categorical axis; samples maps each method to draws of shape (draws, cases), or to a list of draws per case."""
    samples = samples if isinstance(samples, dict) else {None: samples}
    at = np.arange(len(names))
    for (label, draws), shift in zip(samples.items(), dodge(len(samples))):
        q = quantiles(draws, level) if isinstance(draws, np.ndarray) else np.transpose([quantiles(d, level) for d in draws])
        intervals(ax, at, *q, shift=shift, label=label, **kw)
    if true is not None:
        marks(ax, at, true, label="True") if np.ndim(true) else truth(ax, true)
    ax.set(xticks=at, xticklabels=names)


def paths(ax, x, samples, color=TEAL, alpha=None, draws=None, level=None, gradient=False, **kw):
    samples = np.asarray(samples)
    # thins the draws and their lines in a small panel, where a hundred merge into one smear
    room = np.clip(ax.get_position().width * ax.figure.get_figwidth() / ROOMY, 0.25, 1)
    draws = draws or round(100 * room)
    if "linewidth" not in kw:
        kw.setdefault("lw", plt.rcParams["lines.linewidth"] * room ** 0.5)
    if level:
        band(ax, x, samples, level, color=REFERENCE, alpha=0.3, lw=0, label=f"{100 * level:g}% interval")
    keep = np.linspace(0, len(samples) - 1, min(draws, len(samples))).astype(int)
    if not gradient:
        return ax.plot(x, samples[keep].T, color=color, alpha=alpha or 0.1 / room, **kw)
    colours = steps("heat" if gradient is True else gradient)
    sigmas = np.abs(samples[keep] - samples.mean(0)) / (samples.std(0) + np.finfo(float).tiny)
    points = np.stack([np.broadcast_to(x, sigmas.shape), samples[keep]], -1)
    ax.plot([], [], color=colours[0], label=kw.pop("label", None))
    depth = np.minimum((sigmas[:, :-1] + sigmas[:, 1:]) // 2, 2)
    # cuts a draw only where it crosses into another band, so it stays a few vector paths
    runs = []
    for line, bands in zip(points, depth):
        cuts = np.flatnonzero(np.diff(bands)) + 1
        runs += [(bands[a], line[a:b + 1]) for a, b in zip(np.r_[0, cuts], np.r_[cuts, len(bands)])]
    runs.sort(key=lambda run: -run[0])
    lines = LineCollection(
        [run[1] for run in runs], array=np.array([run[0] for run in runs]), cmap=ListedColormap(colours), clim=(-0.5, 2.5),
        alpha=alpha or 0.4, capstyle="butt", **kw)
    ax.add_collection(lines)
    ax.autoscale_view()
    return lines


def posterior(ax, x, samples, style=Style.BAND, color=CRIMSON, **kw):
    """Draws a posterior from its draws as a band with its median, as flat draws, or as draws shaded by standard deviations from the mean; color is a colour or a ramp, and a ramp gives its darkest shade to a band and to flat draws."""
    style, flat = Style(style), color if is_color_like(color) else to_hex(steps(color)[0])
    if style is Style.BAND:
        return ribbon(ax, x, samples, color=flat, **kw)
    return paths(ax, x, samples, color=flat, gradient=style is Style.GRADIENT and color, **kw)


def heatmap(ax, x, y, z, ramp="heat", center=None, label=None, bar=True, **kw):
    cmap = low_to_high(ramp)
    if center is not None:
        reach = np.nanmax(np.abs(z - center))
        named = isinstance(ramp, str) and ramp in KINDS["diverging"]
        cmap = LinearSegmentedColormap.from_list(ramp, COMBOS[ramp]) if named else DIVERGING
        kw = {"vmin": center - reach, "vmax": center + reach, **kw}
    mesh = ax.pcolormesh(x, y, z, cmap=cmap, shading="auto", rasterized=True, **kw)
    if bar:
        ax.figure.colorbar(mesh, ax=ax, label=label, pad=0.03).outline.set_visible(False)
    return mesh


def heatmaps(axes, x, y, zs, ramp="heat", center=None, label=None, **kw):
    axes = np.ravel(axes)
    low, high = min(np.nanmin(z) for z in zs), max(np.nanmax(z) for z in zs)
    if center is not None:
        reach = max(np.nanmax(np.abs(z - center)) for z in zs)
        low, high = center - reach, center + reach
    meshes = [heatmap(ax, x, y, z, ramp, center, bar=False, **{"vmin": low, "vmax": high, **kw}) for ax, z in zip(axes, zs)]
    axes[0].figure.colorbar(meshes[0], ax=list(axes), label=label, pad=0.03).outline.set_visible(False)
    return meshes


def surface(ax, x, y, z, ramp="heat", label=None, **kw):
    cmap, norm = low_to_high(ramp), Normalize(np.nanmin(z), np.nanmax(z))
    # colours each facet by its highest corner, so the peaks reach the end of the ramp
    peak = np.maximum.reduce([z[:-1, :-1], z[1:, :-1], z[:-1, 1:], z[1:, 1:]])
    faces = ax.plot_surface(
        x, y, z, facecolors=cmap(norm(peak)), lw=0, shade=False, rstride=1, cstride=1, rasterized=True, **kw)
    ax.figure.colorbar(ScalarMappable(norm, cmap), ax=ax, label=label, shrink=0.6, pad=0.12).outline.set_visible(False)
    ax.set_facecolor("none")
    for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
        axis.pane.set(facecolor="none", edgecolor=plt.rcParams["grid.color"])
        axis._axinfo["grid"].update(color=plt.rcParams["grid.color"], linewidth=0.4)
    return faces


def density(ax, samples, fill=False, **kw):
    kw.setdefault("bw_method", _robust_bandwidth)
    return sns.kdeplot(x=np.asarray(samples), ax=ax, fill=fill, **kw)


def _robust_bandwidth(kde):
    x = kde.dataset.ravel()
    spread = min(x.std(ddof=1), np.subtract(*np.quantile(x, [0.75, 0.25])) / 1.349)
    return 0.9 * spread * x.size ** -0.2 / x.std(ddof=1)


def colour_bar(ax, mappable, label=None, ticks=None):
    bar = ax.figure.colorbar(mappable, ax=ax, label=label, pad=0.03, ticks=ticks)
    bar.outline.set_visible(False)
    return bar


def bare(ax):
    ax.tick_params(length=0)
    ax.spines[:].set_color("none")


def correlation(ax, table, names, ramp="orchid", digits=2):
    r = np.corrcoef(np.asarray(table), rowvar=False)
    at = np.arange(len(names))
    mesh = heatmap(ax, at, at, r, ramp, center=0 if ramp is None else None, label="Correlation", vmin=-1, vmax=1)
    for (i, j), value in np.ndenumerate(r):
        ink = "white" if luma(mesh.cmap(mesh.norm(value))) < 0.5 else "0.15"
        ax.text(j, i, f"{value:.{digits}f}", ha="center", va="center", size="small", color=ink)
    ax.set(xticks=at, xticklabels=names, yticks=at, yticklabels=names, aspect="equal")
    ax.invert_yaxis()
    bare(ax)
    return mesh


def ridges(ax, groups, labels, colors=None, overlap=0.6, alpha=0.75):
    from scipy.stats import gaussian_kde
    colors = ramp(len(groups), "pastel") if colors is None else colors
    lo, hi = min(map(np.min, groups)), max(map(np.max, groups))
    x = np.linspace(lo - 0.05 * (hi - lo), hi + 0.05 * (hi - lo), 400)
    for row, (group, color) in enumerate(zip(groups, colors)):
        curve = gaussian_kde(group, _robust_bandwidth)(x)
        base, top = len(groups) - 1 - row, len(groups) - 1 - row + (1 + overlap) * curve / curve.max()
        ax.fill_between(x, base, top, color=color, alpha=alpha, lw=0, zorder=2 * row)
        ax.plot(x, top, color=deeper(color), lw=0.8, zorder=2 * row + 1)
        ax.axhline(base, color=deeper(color), lw=0.5, zorder=2 * row + 1)
    ax.set(yticks=np.arange(len(groups)), yticklabels=labels[::-1], ylim=(-0.1, len(groups) + overlap))
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_color("none")


def violins(ax, groups, labels, colors=None, points=True, seed=0):
    colors = ramp(len(groups), "pastel") if colors is None else colors
    at = np.arange(len(groups))
    bodies = ax.violinplot(groups, at, widths=0.8, showextrema=False)["bodies"]
    jitter = np.random.default_rng(seed)
    for spot, group, body, color in zip(at, groups, bodies, colors):
        body.set(facecolor=color, edgecolor=deeper(color), alpha=0.8, lw=0.8)
        if points:
            ax.scatter(spot + jitter.uniform(-0.12, 0.12, len(group)), group, s=2, color=deeper(color, 0.2), lw=0, zorder=3)
        ax.plot([spot - 0.18, spot + 0.18], [np.median(group)] * 2, color=deeper(color, 0.25), lw=1.2, zorder=4)
    ax.set(xticks=at, xticklabels=labels)
    return bodies


def fit_line(ax, x, y, color=TRUE, stats=True, **kw):
    x, y = np.asarray(x, float), np.asarray(y, float)
    slope, intercept = np.polyfit(x, y, 1)
    ends = np.array([x.min(), x.max()])
    line = ax.plot(ends, intercept + slope * ends, color=color, lw=1.2, zorder=4, **kw)[0]
    if stats:
        ax.text(0.98, 0.98, f"r = {np.corrcoef(x, y)[0, 1]:.2f}, n = {len(x)}", transform=ax.transAxes,
                ha="right", va="top", size="small", color="0.35")
    return line


def scatter_fit(ax, x, y, color=CRIMSON, jitter=0.0, seed=0, **kw):
    x = np.asarray(x, float) + np.random.default_rng(seed).uniform(-jitter, jitter, len(x))
    dots = ax.scatter(x, y, s=9, color=color, alpha=0.75, lw=0, zorder=3, **kw)
    fit_line(ax, x, y, color=deeper(color, 0.2))
    return dots


def density_scatter(ax, x, y, ramp="orchid", fit=True, label="Density"):
    from scipy.stats import gaussian_kde
    x, y = np.asarray(x, float), np.asarray(y, float)
    crowd = gaussian_kde(np.vstack([x, y]))(np.vstack([x, y]))
    order = np.argsort(crowd)
    dots = ax.scatter(x[order], y[order], c=crowd[order], cmap=low_to_high(ramp), s=6, lw=0, zorder=3)
    colour_bar(ax, dots, label, ticks=[])
    if fit:
        fit_line(ax, x, y, stats=False)
    return dots


def density_contours(ax, x, y, ramp="orchid", levels=10, points=True, label="Density"):
    from scipy.stats import gaussian_kde
    x, y = np.asarray(x, float), np.asarray(y, float)
    pad = 0.15 * np.array([np.ptp(x), np.ptp(y)])
    gx, gy = np.meshgrid(np.linspace(x.min() - pad[0], x.max() + pad[0], 120), np.linspace(y.min() - pad[1], y.max() + pad[1], 120))
    z = gaussian_kde(np.vstack([x, y]))(np.vstack([gx.ravel(), gy.ravel()])).reshape(gx.shape)
    steps = np.linspace(z.max() / levels, z.max(), levels)
    filled = ax.contourf(gx, gy, z, levels=steps, cmap=low_to_high(ramp), zorder=1)
    ax.contour(gx, gy, z, levels=steps, colors="white", linewidths=0.4, zorder=2)
    if points:
        ax.scatter(x, y, s=1.5, color="0.35", lw=0, zorder=3)
    colour_bar(ax, filled, label, ticks=[])
    return filled


def histogram(ax, values, bins=30, ramp="orchid", mark=None, **kw):
    counts, edges, bars = ax.hist(values, bins=bins, lw=0, **kw)
    cmap = low_to_high(ramp)
    centres = (edges[:-1] + edges[1:]) / 2
    for bar, centre in zip(bars, Normalize(edges[0], edges[-1])(centres)):
        bar.set_facecolor(cmap(0.15 + 0.85 * centre))
    if mark is not None:
        ax.axvline(mark, color=TRUE, ls="--", lw=0.8, zorder=3)
    return bars


def stream(ax, x, ys, labels=None, colors=None):
    colors = ramp(len(ys), "orchid") if colors is None else colors
    layers = ax.stackplot(x, ys, labels=labels or (), colors=colors, baseline="wiggle", edgecolor="white", lw=0.4)
    ax.set_yticks([])
    ax.spines["left"].set_color("none")
    return layers


def parallel(ax, table, names, color_by=None, ramp="orchid", label=None, alpha=0.35):
    table = np.asarray(table, float)
    low, high = table.min(0), table.max(0)
    scaled = (table - low) / np.where(high > low, high - low, 1)
    at = np.arange(len(names))
    lines = LineCollection([np.column_stack([at, row]) for row in scaled], lw=0.5, alpha=alpha, zorder=2)
    if color_by is None:
        lines.set_color(REFERENCE)
    else:
        lines.set(array=np.asarray(color_by, float), cmap=low_to_high(ramp))
        colour_bar(ax, lines, label).solids.set_alpha(1)
    ax.add_collection(lines)
    for spot, lo, hi in zip(at, low, high):
        ax.plot([spot, spot], [0, 1], color=Colour.PURPLE, lw=1.0, zorder=3)
        ax.text(spot, -0.04, f"{lo:.3g}", ha="center", va="top", size="small", color="0.35")
        ax.text(spot, 1.04, f"{hi:.3g}", ha="center", va="bottom", size="small", color="0.35")
    ax.set(xticks=at, xticklabels=names, xlim=(-0.2, len(names) - 0.8), ylim=(-0.12, 1.12), yticks=[])
    ax.xaxis.set_ticks_position("top")
    bare(ax)
    return lines


def shade(ax):
    ax.set_facecolor("0.85")


def region(ax, corners, color, dashed=False, **kw):
    style = {"ls": "--", "lw": 0.8} if dashed else {"lw": 1.6}
    return ax.add_patch(Polygon(corners, fill=False, ec=color, **style, **kw))


def contours(ax, x, y, z, levels, colors, within=None, **kw):
    lines = ax.contour(x, y, z, levels=levels, colors=colors, linewidths=0.6, **kw)
    lines.set_clip_path(within)
    return lines


def level_key(ax, labels, colors, title=None):
    for i, (label, color) in enumerate(zip(labels, colors)):
        ax.annotate(
            label, ((i + 0.5) / len(labels), 1), xycoords="axes fraction", xytext=(0, 8), textcoords="offset points",
            ha="center", size="small", bbox={"boxstyle": "round,pad=0.12", "fc": "none", "ec": color, "lw": 0.8})
    if title:
        ax.annotate(title, (1, 1), xycoords="axes fraction", xytext=(0, 20), textcoords="offset points", ha="right")


def grid(ax):
    ax.minorticks_on()
    ax.tick_params(which="minor", length=0)
    ax.grid(which="major", color=REFERENCE, lw=0.4, alpha=0.4)
    ax.grid(which="minor", color=REFERENCE, lw=0.2, alpha=0.3)
    ax.set_axisbelow(True)


def signal(ax, x, y, color=Colour.BLUE, **kw):
    return ax.plot(x, y, color=color, ls=(0, (3, 3)), lw=0.3, **kw)


def zoom(wide, detail, x0, x1, room=0.12):
    fig, rc = wide.figure, plt.rcParams
    fig.get_layout_engine().set(hspace=room)
    labels = SPINE_OFFSET + rc["xtick.major.size"] + rc["xtick.major.pad"] + 1.4 * rc["font.size"]
    below_labels = offset_copy(wide.get_xaxis_transform(), fig, y=-labels, units="points")
    for start, end in zip((x0, x1), detail.dataLim.intervalx):
        fig.add_artist(ConnectionPatch(
            (start, 0), (end, 1), below_labels, detail.get_xaxis_transform(), color=TRUE, ls="--", lw=0.5))


def split(ax, x, overshoot=0.12):
    return ax.axvline(x, -overshoot, 1 + overshoot, color=TRUE, ls="--", lw=0.8, clip_on=False)


def legend_above(target, gap=0.18, ncols=None, **kw):
    axes = target.axes if isinstance(target, Figure) else [target]
    unique = {label: h for ax in axes for h, label in zip(*ax.get_legend_handles_labels())}
    handles = [
        Line2D([], [], color=h.get_color(), ls=h.get_linestyle(), marker=h.get_marker(), ms=h.get_markersize(), mfc=h.get_markerfacecolor(), mec=h.get_markeredgecolor())
        if isinstance(h, Line2D) else h
        for h in unique.values()
    ]
    # wraps five or more entries onto two rows, so the legend stays inside the page width
    ncols = ncols or (len(unique) if len(unique) < 5 else -(-len(unique) // 2))
    if isinstance(target, Figure):
        return target.legend(handles, unique.keys(), ncols=ncols, **{"loc": "outside upper right", **kw})
    return target.legend(
        handles, unique.keys(), ncols=ncols,
        loc="lower right", bbox_to_anchor=(1, 1 + gap), borderaxespad=0, **kw,
    )


def tag(fig, text):
    return fig.suptitle(text, x=0.01, ha="left", size=plt.rcParams["font.size"])


def percent(text):
    if plt.rcParams["text.usetex"]:
        return re.sub(r"(?<!\\)%", r"\\%", text)
    return "$".join(part if i % 2 else part.replace(r"\%", "%") for i, part in enumerate(text.split("$")))


def loose(ax):
    if ax.images or any(isinstance(c, QuadMesh) for c in ax.collections):
        return []
    automatic = {"linear": MaxNLocator, "log": LogLocator}
    axes = {name: getattr(ax, f"{name}axis") for name in "xy"}
    return [name for name, axis in axes.items() if isinstance(axis.get_major_locator(), automatic.get(axis.get_scale(), ()))]


def log_ticks(lo, hi, room=6):
    """Gives log ticks enclosing lo and hi, at most room steps apart: decades, or 1-2-5 or 1-3 steps when the data spans under two decades."""
    first, last = np.floor(np.log10(lo * 1.02)), np.ceil(np.log10(hi / 1.02))
    for marks in ([1, 2, 5], [1, 3]) if hi < 100 * lo else ():
        steps = np.outer(10.0 ** np.arange(first, last + 1), marks).ravel()
        ticks = steps[np.searchsorted(steps, lo * 1.02, "right") - 1:np.searchsorted(steps, hi / 1.02) + 1]
        if len(ticks) <= room + 1:
            return ticks
    stride = max(1, -(-(last - first) // room))
    return 10.0 ** np.arange(first, last + stride, stride)


def power(value, _=None):
    exponent = int(np.floor(np.log10(value)))
    mantissa = round(value / 10.0 ** exponent)
    return rf"${mantissa}\times10^{{{exponent}}}$" if mantissa > 1 else rf"$10^{{{exponent}}}$"


def cover(ax):
    for name in loose(ax):
        axis = getattr(ax, f"{name}axis")
        siblings = getattr(ax, f"get_shared_{name}_axes")().get_siblings(ax)
        lo, hi = np.transpose([getattr(s, f"{name}axis").get_data_interval() for s in siblings])
        lo, hi, view = lo.min(), hi.max(), axis.get_view_interval()
        if not (np.isfinite([lo, hi]).all() and view[0] < view[1]):
            continue
        if not getattr(ax, f"get_autoscale{name}_on")():
            lo, hi = view
        if axis.get_scale() == "log":
            ticks = log_ticks(max(lo, view[0]), min(hi, view[1]), axis.get_tick_space())
            axis.set_ticks(ticks)
            if len(ticks) > 1 and ticks[1] < 10 * ticks[0]:
                # writes ticks between decades as plain numbers when those are short, and drops the minor ticks that would crowd them
                short = ticks[0] >= 1e-3 and ticks[-1] < 1e5
                axis.set_major_formatter(FuncFormatter((lambda value, _: f"{value:g}") if short else power))
                axis.set_minor_locator(NullLocator())
            continue
        step = np.diff(axis.get_major_locator().tick_values(*view))[0]
        lo, hi = max(lo, view[0]) / step, min(hi, view[1]) / step
        # lets data pass the last tick by a line width before adding a whole step for it
        slack = 0.03 * (hi - lo)
        axis.set_ticks(np.arange(np.floor(lo + slack), np.ceil(hi - slack) + 1) * step)


def overlaps(fig):
    # places legend text at the figure's own dpi, which the SVG writer leaves at 72
    fig.draw_without_rendering()
    hidden = {id(label) for ax in fig.axes for axis in (ax.xaxis, ax.yaxis)
              for tick in (*axis.get_major_ticks(), *axis.get_minor_ticks())
              if not min(axis.get_view_interval()) <= tick.get_loc() <= max(axis.get_view_interval())
              for label in (tick.label1, tick.label2)}
    # skips slanted text, whose upright box covers more than its ink
    texts = [t for t in fig.findobj(Text) if t.get_visible() and t.get_text().strip() and id(t) not in hidden and t.get_rotation() % 90 == 0]
    boxes = [t.get_window_extent() for t in texts]
    return [(a.get_text(), b.get_text()) for i, (a, box) in enumerate(zip(texts, boxes))
            for b, other in zip(texts[i + 1:], boxes[i + 1:]) if box.overlaps(other)]


def fit(fig):
    """Grows the figure until its flattest panel has the shape subplots was asked for, so legends and labels never squeeze the data."""
    aspect = getattr(fig, "panel_aspect", None)
    panels = [ax for ax in fig.axes if ax.get_label() != "<colorbar>" and ax.name == "rectilinear" and ax.get_subplotspec()]
    for _ in range(2 if aspect and panels else 0):
        fig.draw_without_rendering()
        width, height = fig.get_size_inches()
        short = max(aspect * ax.get_position().width * width - ax.get_position().height * height for ax in panels)
        if short < 0.02:
            break
        fig.set_figheight(height + short * panels[0].get_gridspec().nrows)


SMALLEST_TEXT = 7


def tiny_text(fig):
    return sorted((text.get_fontsize(), text.get_text()) for text in fig.findobj(Text)
                  if text.get_visible() and text.get_text().strip() and text.get_fontsize() < SMALLEST_TEXT)


def check(fig, name):
    tiny = tiny_text(fig)
    if tiny:
        warnings.warn(f"{name}: {len(tiny)} labels are under {SMALLEST_TEXT} pt, smallest {tiny[0][1]!r} at {tiny[0][0]:.1f} pt "
                      "(checklist 3): text should be near caption size, never much smaller", stacklevel=4)
    pairs = overlaps(fig)
    if pairs:
        warnings.warn(f"{name}: {len(pairs)} pairs of labels overlap, first {pairs[0][0]!r} and {pairs[0][1]!r} "
                      "(checklist 6): fewer ticks, fewer columns, or more room", stacklevel=4)
    panels = [ax for ax in fig.axes if ax.get_label() != "<colorbar>" and ax.axison and ax.name == "rectilinear"]
    spans = [ax.get_subplotspec() for ax in panels if ax.get_subplotspec() and len(ax.get_xticks())]
    width = min((fig.get_figwidth() * len(s.colspan) / s.get_gridspec().ncols for s in spans), default=NARROW)
    if width < NARROW:
        warnings.warn(f"{name}: panels are {width:.1f} in wide (checklist 6): lf.cases to stack the cases as rows, fewer columns, or a wider page", stacklevel=4)
    height = min((ax.get_position().height * fig.get_figheight() for ax in panels), default=FLAT)
    if height < FLAT:
        warnings.warn(f"{name}: panels are {height:.1f} in tall (checklist 6): a larger aspect, fewer rows, or a legend with fewer rows", stacklevel=4)
    for ax in panels:
        bars = [np.array(c.lines[2][0].get_segments())[:, :, 1] for c in ax.containers if isinstance(c, ErrorbarContainer)]
        if not bars or len({len(b) for b in bars}) > 1 or len(bars[0]) < 4 or ax.get_yscale() != "linear":
            continue
        ends = np.concatenate(bars, axis=1)
        extreme = np.abs(ends.mean(1) - np.median(ends)).argmax()
        apart, rest = ends[extreme], np.delete(ends, extreme, 0)
        if (apart.min() > rest.max() or apart.max() < rest.min()) and np.ptp(rest) < np.ptp(ends) / 3:
            warnings.warn(f"{name}: one x position sets the range of {ax.get_ylabel()!r} (checklist 13): "
                          "a log axis, or that position in its own panel", stacklevel=4)


def finish(fig, trim, name):
    if getattr(fig, "finished", False):
        return
    for text in fig.findobj(Text):
        text.set_text(percent(text.get_text()))
    for ax in fig.axes:
        for axis in (ax.xaxis, ax.yaxis):
            if isinstance(axis.get_major_formatter(), FixedFormatter):
                axis.get_major_formatter().seq = [percent(label) for label in axis.get_major_formatter().seq]
    for ax in fig.axes:
        if len(ax.get_shared_x_axes().get_siblings(ax)) > 1 and not ax.xaxis.get_tick_params().get("labelbottom", True):
            ax.set_xlabel("")
    fit(fig)
    panels = [ax for ax in fig.axes if trim and ax.get_label() != "<colorbar>" and ax.name == "rectilinear" and ax.axison]
    if any(loose(ax) for ax in panels):
        # settles the layout first, so the tick count fits the final panel size
        fig.draw_without_rendering()
    for ax in panels:
        # widens each automatic axis to the ticks enclosing its data, so a trimmed spine never stops short of it
        cover(ax)
        sns.despine(ax=ax, offset=SPINE_OFFSET, trim=True)
    fig.finished = True
    check(fig, name)


FILM_DPI = 200
MOVING = ("gif", "mp4")


def film_writer(film, kind):
    fps = 1000 / film.event_source.interval
    if not FFMpegWriter.isAvailable():
        return "pillow"
    return FFMpegWriter(fps=fps, extra_args=None if kind == "gif" else ["-crf", "12", "-preset", "slow"])


def animate(fig, draw, frames, fps=10, trim=True):
    frames = list(frames)
    fixed = {ax: set(ax.get_children()) for ax in fig.axes}

    def step(frame):
        for ax, kept in fixed.items():
            for artist in set(ax.get_children()) - kept:
                artist.remove()
            ax.set_prop_cycle(None)
        draw(frame)

    step(frames[-1])
    finish(fig, trim, "this animation")
    for ax in fig.axes:
        ax.autoscale(False)
    film = FuncAnimation(fig, step, frames=frames, interval=1000 / fps)
    film.figure, film.rest = fig, partial(step, frames[-1])
    return film


WEB_FONT = "CMU Serif, Latin Modern Roman, Times New Roman, serif"
INK = "#262626"
PIXELS_PER_POINT = 96 / 72


def hexes(colours):
    return [to_hex(colour) for colour in colours]


def ramp_hexes(name, n=9):
    return hexes(low_to_high(name)(np.linspace(0, 1, n)))


def web_size(width=TEXT_WIDTH, aspect=0.62, font_size=10):
    return round(width * 96), round(width * 96 * aspect), round(font_size * PIXELS_PER_POINT)


def plotnine_theme(width=TEXT_WIDTH, aspect=0.62, font_size=10):
    import plotnine as p9
    line = p9.element_line(color=INK, size=0.6)
    theme = p9.theme_classic(base_size=font_size, base_family="serif") + p9.theme(
        figure_size=(width, width * aspect), axis_line=line, axis_ticks=line, text=p9.element_text(color=INK),
        legend_position="top", legend_title=p9.element_blank(), strip_background=p9.element_blank(),
        panel_grid=p9.element_blank(), dpi=FILM_DPI)
    p9.theme_set(theme)
    return theme


def plotnine_colours(ramp=None, fill=False):
    import plotnine as p9
    if ramp is None:
        return (p9.scale_fill_manual if fill else p9.scale_colour_manual)(values=hexes(CYCLE))
    return (p9.scale_fill_gradientn if fill else p9.scale_colour_gradientn)(colors=ramp_hexes(ramp))


def altair_theme(width=TEXT_WIDTH, aspect=0.62, font_size=10, ramp="orchid"):
    import altair as alt
    across, down, size = web_size(width, aspect, font_size)
    text = {"labelFont": WEB_FONT, "titleFont": WEB_FONT, "labelFontSize": size, "titleFontSize": size, "titleFontWeight": "normal", "labelColor": INK, "titleColor": INK}
    config = {"config": {
        "font": WEB_FONT, "background": "white", "view": {"stroke": None, "continuousWidth": across, "continuousHeight": down},
        "axis": {**text, "grid": False, "domainColor": INK, "tickColor": INK, "domainWidth": 0.8, "tickWidth": 0.8, "tickSize": 5, "labelPadding": 3, "offset": 6, "tickCount": 6},
        "legend": {**text, "orient": "top", "title": None},
        "header": {**text},
        "range": {"category": hexes(CYCLE), "ramp": ramp_hexes(ramp), "heatmap": ramp_hexes(ramp), "diverging": hexes([TEAL, "white", CRIMSON])},
        "mark": {"color": to_hex(CRIMSON)},
    }}
    alt.themes.register("labfigs", lambda: config)
    alt.themes.enable("labfigs")
    return config


def plotly_theme(width=TEXT_WIDTH, aspect=0.62, font_size=10, ramp="orchid"):
    import plotly.graph_objects as go
    import plotly.io as pio
    across, down, size = web_size(width, aspect, font_size)
    axis = {"showgrid": False, "zeroline": False, "showline": True, "linecolor": INK, "linewidth": 0.8,
            "ticks": "outside", "tickcolor": INK, "tickwidth": 0.8, "ticklen": 5, "title": {"standoff": 8}}
    scale = [[stop, colour] for stop, colour in zip(np.linspace(0, 1, 9), ramp_hexes(ramp))]
    pio.templates["labfigs"] = go.layout.Template(layout={
        "font": {"family": WEB_FONT, "size": size, "color": INK}, "colorway": hexes(CYCLE),
        "colorscale": {"sequential": scale, "diverging": [[0, to_hex(TEAL)], [0.5, "#ffffff"], [1, to_hex(CRIMSON)]]},
        "paper_bgcolor": "white", "plot_bgcolor": "white", "xaxis": axis, "yaxis": axis,
        "legend": {"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "right", "x": 1, "title": {"text": ""}},
        "width": across, "height": down, "margin": {"l": 60, "r": 20, "t": 40, "b": 50},
    })
    pio.templates.default = "labfigs"
    pio.renderers.default = "notebook_connected"
    return pio.templates["labfigs"]


def is_matplotlib(fig):
    return isinstance(fig, (Figure, Animation))


def save_chart(chart, written):
    for file in written:
        if hasattr(chart, "write_image"):
            chart.write_html(file) if file.suffix == ".html" else chart.write_image(file)
        elif type(chart).__module__.startswith("plotnine"):
            chart.save(file, verbose=False)
        else:
            chart.save(file)


def show(fig, trim=True, dpi=FILM_DPI):
    """Frames the data, trims the spines, checks the layout, and puts the figure under the cell."""
    from IPython.display import HTML, display
    if not is_matplotlib(fig):
        return display(fig)
    if isinstance(fig, Animation):
        if FFMpegWriter.isAvailable():
            with tempfile.TemporaryDirectory() as folder:
                fig.save(Path(folder) / "film.mp4", writer=film_writer(fig, "mp4"), dpi=dpi)
                video = base64.b64encode((Path(folder) / "film.mp4").read_bytes()).decode()
            display(HTML(f'<video controls loop autoplay muted playsinline style="max-width:100%" src="data:video/mp4;base64,{video}"></video>'))
        else:
            display(HTML(fig.to_jshtml(default_mode="loop")))
        return plt.close(fig.figure)
    finish(fig, trim, "this figure")
    display(fig)
    # keeps the notebook from showing the figure a second time when the cell ends
    plt.close(fig)


def save(fig, path, trim=True, formats=None, dpi=FILM_DPI):
    """Writes the figure once per format: "svg", "pdf", "png" or any other type matplotlib knows."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    if not is_matplotlib(fig):
        written = [Path(path).with_suffix(f".{ext}") for ext in formats or ("svg",)]
        save_chart(fig, written)
        return print("Saved", ", ".join(map(str, written)))
    film, fig = (fig, fig.figure) if isinstance(fig, Animation) else (None, fig)
    finish(fig, trim, Path(path).name)
    written = [Path(path).with_suffix(f".{ext}") for ext in formats or (("gif",) if film else ("svg",))]
    for file in written:
        if film and file.suffix[1:] in MOVING:
            film.save(file, writer=film_writer(film, file.suffix[1:]), dpi=dpi)
            continue
        if film:
            film.rest()
        fig.savefig(file)
    print("Saved", ", ".join(map(str, written)))


def notebook(draft, target):
    cells = []
    for chunk in re.split(r"^# %%", Path(draft).read_text(), flags=re.M)[1:]:
        head, _, body = chunk.partition("\n")
        markdown = "[markdown]" in head
        text = re.sub(r"^# ?", "", body.strip("\n"), flags=re.M) if markdown else body.strip("\n")
        cell = {"cell_type": "markdown" if markdown else "code", "id": f"cell-{len(cells)}", "metadata": {}, "source": text.splitlines(keepends=True)}
        cells.append(cell if markdown else cell | {"execution_count": None, "outputs": []})
    spec = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "language_info": {"name": "python"}}
    target = Path(target).with_suffix(".ipynb")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"cells": cells, "metadata": spec, "nbformat": 4, "nbformat_minor": 5}, indent=1) + "\n")
    return target


if __name__ == "__main__":
    print(notebook(*sys.argv[1:]))
