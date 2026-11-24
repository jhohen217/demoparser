"""Project a velocity onto the installed standing gait triangulation."""
from dataclasses import dataclass
from math import dist, isfinite


def cross(x, y):
    return x[0] * y[1] - x[1] * y[0]


def difference(x, y):
    return x[0] - y[0], x[1] - y[1]


@dataclass(frozen=True)
class StandingVelocityGrid:
    coordinates: tuple
    clips: tuple
    triangles: tuple
    hull: tuple

    @classmethod
    def from_graph(cls, nodes):
        grid = nodes[236]["definition"]
        indices = grid["m_indices"]
        require = (grid["_class"] == "CNmBlend2DNode::CDefinition" and len(indices) % 3 == 0
                   and grid["m_hullIndices"][0] == grid["m_hullIndices"][-1])
        if not require:
            raise ValueError("Expected the installed standing velocity triangulation")
        return cls(tuple(map(tuple, grid["m_values"])),
                   tuple(nodes[i]["path"].rsplit("/", 1)[1] for i in grid["m_sourceNodeIndices"]),
                   tuple(tuple(indices[i:i+3]) for i in range(0, len(indices), 3)),
                   tuple(grid["m_hullIndices"]))

    def weights(self, velocity):
        if len(velocity) != 2 or not all(isfinite(v) for v in velocity):
            raise ValueError("Expected finite two-dimensional velocity")
        for i, j, k in self.triangles:
            a, b, c = (self.coordinates[index] for index in (i, j, k))
            ab, ac, av = difference(b, a), difference(c, a), difference(velocity, a)
            determinant = cross(ab, ac)
            second = cross(av, ac) / determinant
            third = cross(ab, av) / determinant
            first = 1 - second - third
            if min(first, second, third) >= -1e-9:
                return self._weighted((i, j, k), (first, second, third))
        candidates = []
        for i, j in zip(self.hull, self.hull[1:]):
            a, b = self.coordinates[i], self.coordinates[j]
            delta, ap = difference(b, a), difference(velocity, a)
            t = min(1, max(0, sum(x*y for x,y in zip(ap, delta)) / sum(x*x for x in delta)))
            point = tuple(x+t*y for x,y in zip(a, delta))
            candidates.append((dist(point, velocity), i, j, t))
        _, i, j, t = min(candidates)
        return self._weighted((i, j), (1-t, t))

    def _weighted(self, indices, weights):
        total = sum(weight for weight in weights if weight > 1e-9)
        return {self.clips[index]: weight / total for index, weight in zip(indices, weights) if weight > 1e-9}

    def point(self, weights):
        coordinates = dict(zip(self.clips, self.coordinates, strict=True))
        return tuple(sum(coordinates[name][axis] * weight for name, weight in weights.items()) for axis in (0, 1))
