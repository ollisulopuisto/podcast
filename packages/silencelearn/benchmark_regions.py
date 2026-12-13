"""Aluehakujen vertailu synteettisellä sanalistalla, ilman äänitiedostoa.

Tallenna vanha moduuli tiedostoon ja anna sen polku ensimmäisenä argumenttina:
    uv run --package silencelearn python packages/silencelearn/benchmark_regions.py BASE
"""

from importlib.util import module_from_spec, spec_from_file_location
from random import Random
from statistics import median
from sys import argv, modules
from time import perf_counter_ns

import silencelearn as head


class _Source:
    def __init__(self, words):
        self.data = words

    def words(self, _ref):
        return self.data


def main():
    spec = spec_from_file_location("baseline", argv[1])
    base = module_from_spec(spec)
    modules[spec.name] = base
    spec.loader.exec_module(base)
    cases = [(500, 1, 250.0), (12_000, 1, 3600.0), (12_000, 30, 10.0),
             (12_000, 300, 3.0), (12_000, 600, 3.0)]
    for size, count, length in cases:
        source = _Source([(i * 0.32, 0.20) for i in range(size)])
        rng = Random(13)
        regions = [
            head.Region("a", i * length, length,
                        0.0 if count == 1 else rng.uniform(0, size * 0.32 - length))
            for i in range(count)
        ]

        def run(mod, source=source, regions=regions):
            words = mod._Words(source)
            return [list(words.in_region(region)) for region in regions]

        assert run(base) == run(head)
        samples = {base: [], head: []}
        for trial in range(13):
            for mod in (base, head) if trial % 2 else (head, base):
                start = perf_counter_ns()
                run(mod)
                samples[mod].append((perf_counter_ns() - start) / 1e6)
        print(size, count, *(round(median(samples[mod]), 3) for mod in (base, head)))


if __name__ == "__main__":
    main()
