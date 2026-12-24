'''
What the shell can complete from the winch configuration.

Each completer is the "shell_complete" of a parameter in winch.cli.  They run
while a command line is being typed, so whatever goes wrong they say nothing,
and they neither run podman nor create the configuration directory.
'''

from functools import cached_property, wraps
from pathlib import Path
import logging
import os

from click.shell_completion import CompletionItem

from .config import (ConfigError, basedir, build_search_path, load_config,
                     parse as parse_config, parse_runs)
from .graph import Graph, INSTANCE_STRUCTURAL_KEYS, generate_instances
from .recipe import resolve as resolve_recipe

# Else warnings go to stderr when logging is not set up, as when completing.
logging.getLogger("winch").addHandler(logging.NullHandler())

# The most values to offer.
LIMIT = 200


class View:
    '''
    The configuration to complete from.
    '''
    def __init__(self, ctx, before=""):
        self.before = before    # terms of a list before the one to complete
        # Click does not run the group itself to complete.
        given = ctx.find_root().params
        config = [os.path.expanduser(c) for c in given.get("config") or ()]
        if not config:
            # load_config() would create the directory of the default.
            config = [str(basedir("winch", assure=False) / "winch.toml")]
        self.config = load_config(config, search_path(ctx))
        self.config.pop("winch", None)
        self.paradigm, self.layers, self.recipes = parse_config(self.config)

    @cached_property
    def instances(self):
        '''
        The data of all I-nodes.
        '''
        if self.paradigm == "old":
            return [d for _, d in Graph(**self.config).I.nodes.data()]
        graph = Graph()
        for name in self.recipes:
            try:
                generate_instances(self.layers, [resolve_recipe(self.layers, self.recipes, name=name)], graph)
            except ConfigError:         # only a base for others
                continue
        return [d for _, d in graph.I.nodes.data()]


def search_path(ctx):
    paths = ctx.find_root().params.get("paths") or ()
    return [os.path.expanduser(d) for d in build_search_path(paths)]


def one_line(text):
    return " ".join(str(text).split()) if text else None


def completer(find=None, *, commas=False):
    '''
    Make a "shell_complete" of a function that yields (value, help) pairs.

    With commas, the last term of a comma-separated list is completed.
    '''
    if find is None:
        return lambda find: completer(find, commas=commas)

    @wraps(find)
    def shell_complete(ctx, param, incomplete):
        before, comma, last = incomplete.rpartition(",") if commas else ("", "", incomplete)
        given = before.split(",")
        try:
            found = dict(find(View(ctx, before), ctx))
        except Exception:       # a traceback would garble the command line being typed
            return []
        # Bash splits a value at whitespace.
        items = [CompletionItem(before + comma + v, help=one_line(h))
                 for v, h in sorted(found.items())
                 if v.startswith(last) and v not in given and v.split() == [v]]
        return items[:LIMIT]

    return shell_complete


@completer
def complete_recipe(view, ctx):
    return [(r.name, r.description) for r in view.recipes.values()]


@completer
def complete_run(view, ctx):
    return [(r.name, r.description or r.image) for r in parse_runs(view.config).values()]


@completer(commas=True)
def complete_stack(view, ctx):
    return [(la.name, la.description) for la in view.layers.values()]


@completer
def complete_set(view, ctx):
    '''
    LAYER.VAR= of the --stack, if given, else of any layer.
    '''
    stack = ctx.params.get("stack")
    names = stack.split(",") if stack else view.layers
    given = {s.partition("=")[0] for s in ctx.params.get("sets") or ()}
    return [(f'{name}.{var}=', f'default {value}')
            for name in names if name in view.layers
            for var, value in view.layers[name].vars.items()
            if f'{name}.{var}' not in given]


@completer
def complete_kind(view, ctx):
    if view.paradigm == "old":
        return [(kind, None) for kind in view.config]
    return []


@completer
def complete_dep(view, ctx):
    '''
    The I-nodes of an old-paradigm config by their image name.
    '''
    if view.paradigm == "old":
        return [(d["image"], d["kind"]) for d in view.instances if "image" in d]
    return []


@completer(commas=True)
def complete_instances(view, ctx):
    if view.paradigm == "old":
        found = [(d["image"], d["kind"]) for d in view.instances if "image" in d]
        return found if view.before else [("all", "all I-nodes"), *found]
    return []


@completer
def complete_image(view, ctx):
    '''
    Images that the config makes, which may not have been built.
    '''
    found = [(d["image"], d["kind"]) for d in view.instances if "image" in d]
    for name in view.recipes:
        try:
            tags = resolve_recipe(view.layers, view.recipes, name=name).image_tags
        except ConfigError:
            continue
        found += [(f'{name}:latest' if tag == "latest" else tag, f'recipe {name}') for tag in tags]
    return found


@completer
def complete_attribute(view, ctx):
    '''
    Attributes that some I-node has.
    '''
    if view.paradigm == "old":
        return [("kind", None), *((key, None) for data in view.config.values() for key in data)]
    return [(key, None) for key in (*INSTANCE_STRUCTURAL_KEYS, *(v for la in view.layers.values() for v in la.vars))
            if key != "parent"]


def complete_log_level(ctx, param, incomplete):
    # Any number is good, too.
    return [CompletionItem(v) for v in ("debug", "info", "warning", "error", "critical")
            if v.startswith(incomplete.lower())]


def complete_file(ctx, param, incomplete):
    return [CompletionItem(incomplete, type="file")]


def complete_dir(ctx, param, incomplete):
    return [CompletionItem(incomplete, type="dir")]


def complete_config(ctx, param, incomplete):
    '''
    A file, or the last of a comma-separated list, also from the search path.
    '''
    before, comma, last = incomplete.rpartition(",")
    head = last[:last.rfind("/") + 1]
    search = search_path(ctx)
    if not comma and not search:
        return complete_file(ctx, param, incomplete)
    found = set()
    for folder in [".", *search]:
        try:
            found |= {head + p.name for p in Path(folder, os.path.expanduser(head)).glob("*.toml")}
        except OSError:
            continue
    found = sorted(f for f in found if f.startswith(last) and f.split() == [f])
    if found or comma:
        return [CompletionItem(before + comma + f) for f in found[:LIMIT]]
    return complete_file(ctx, param, incomplete)
