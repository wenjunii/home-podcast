"""Offline scheduling only. Times are positions on the existing .41 WAVs."""
from collections import defaultdict
import random


class Rotation:
    def __init__(self, cards, *, seed=None):
        self.cards = cards
        self.rng = random.Random(seed)
        self.groups = defaultdict(list)
        for i, card in enumerate(cards):
            self.groups[card["source"]].append(i)
        self.recent = []
        self.previous = {}
        self.cycle = 0
        self.order = []
        self.reset(True, 0)

    def make_order(self, shuffle, first=None):
        """One recording per source, in small thematic groups, with a cooldown at wrap."""
        if not shuffle:
            return list(range(len(self.cards)))
        blocked = set(self.recent)
        buckets = defaultdict(list)
        opening = []
        for source, choices in self.groups.items():
            if first in choices:
                opening.append(first)
                continue
            alternatives = [i for i in choices if i != self.previous.get(source)]
            pick = self.rng.choice(alternatives or choices)
            theme = self.rng.choice(self.cards[pick]["themes"])
            buckets[theme].append(pick)
        for values in buckets.values():
            self.rng.shuffle(values)
        last = None
        while buckets:
            safe = [k for k, values in buckets.items() if any(
                self.cards[i]["source"] not in blocked for i in values)]
            keys = safe or list(buckets)
            last = self.rng.choice([k for k in keys if k != last] or keys)
            for _ in range(self.rng.randint(2, 3)):
                values = buckets[last]
                pick = next((i for i in values if self.cards[i]["source"] not in blocked), None)
                if pick is None:
                    if safe:
                        break
                    pick = values[0]
                values.remove(pick)
                opening.append(pick)
                if len(opening) >= 12:
                    blocked.clear()
                if not values:
                    del buckets[last]
                    break
        return opening

    def remember(self, index):
        source = self.cards[index]["source"]
        self.previous[source] = index
        self.recent = (self.recent + [source])[-12:]

    @property
    def current(self):
        return self.order[self.position]

    def reset(self, shuffle, first=None):
        self.shuffle = shuffle
        self.order = self.make_order(shuffle, first)
        self.position = 0 if first is None else self.order.index(first)
        self.outgoing = None
        self.lead = False
        self.wrapped = False

    def choose(self, index):
        if index not in self.order:
            # A deliberate menu jump may select the alternate recording.
            source = self.cards[index]["source"]
            slot = next(k for k, i in enumerate(self.order) if self.cards[i]["source"] == source)
            self.order[slot] = index
        self.position = self.order.index(index)
        self.outgoing = None
        self.lead = self.wrapped = False

    def reshuffle(self):
        # A manual reshuffle never repeats a source already in this cycle.
        played = self.order[:self.position + 1]
        used = {self.cards[i]["source"] for i in played}
        self.order = played + [i for i in self.make_order(True) if self.cards[i]["source"] not in used]

    def advance(self, loop):
        old = self.current
        last = self.position == len(self.order) - 1
        if last and not loop:
            return False
        self.remember(old)
        if last:
            self.cycle += 1
            self.reset(self.shuffle)
        else:
            self.position += 1
        self.outgoing = old
        self.wrapped = last
        self.lead = True
        return True

    def tick(self, ms, stories, playing, loop):
        """Return a seek in source ms, 'stop', or None. Called once per TD frame."""
        row = stories[self.current]
        if self.lead:
            # A seek lands in the silence *before* the chosen story. The gap
            # before source #1 is the tail of the locked WAV (native loop).
            if row["start_ms"] <= ms < row["content_end_ms"]:
                self.lead = False
            return None
        if not playing:
            return None
        left = row["end_ms"] - ms
        if not 0 <= left <= 500:
            return None
        if not self.advance(loop):
            return "stop"
        target = stories[self.current]["start_ms"] or stories[-1]["end_ms"]
        return None if target == row["end_ms"] else target - left
