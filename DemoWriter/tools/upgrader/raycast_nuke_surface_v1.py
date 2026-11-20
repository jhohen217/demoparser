"""Intersect paused camera rays with a VRF world geometry export."""

import json
import math
import mmap
from pathlib import Path
import struct

import numpy as np


INCH_METERS = .0254
WIDTH, HEIGHT = 1136, 640
COMPONENT_TYPES = {5123: '<u2', 5125: '<u4', 5126: '<f4'}
TOOL_GEOMETRY = ('_mesh_blocklight', '_mesh_blockbullets', '_mesh_nodraw', '_mesh_invisible')


def source_ray(camera, pixel, horizontal_fov=90.0):
    pitch, yaw = map(math.radians, map(float, camera[3:]))
    forward = np.array([math.cos(pitch)*math.cos(yaw), math.cos(pitch)*math.sin(yaw), -math.sin(pitch)])
    right = np.array([math.sin(yaw), -math.cos(yaw), 0])
    up = np.cross(right, forward)
    x, y = pixel
    vertical = math.tan(math.radians(horizontal_fov)/2) * .75
    direction = (forward + right*((2*(x+.5)/WIDTH-1)*vertical*WIDTH/HEIGHT)
                 + up*((1-2*(y+.5)/HEIGHT)*vertical))
    return direction / np.linalg.norm(direction)


def intersect_triangles(origin, ray, triangles):
    """Distances along the ray, with non-intersecting triangles set to infinity."""
    a, b, c = triangles.transpose(1, 0, 2)
    edge_u, edge_v = b-a, c-a
    normal_u = np.cross(ray, edge_v)
    determinant = np.einsum('ij,ij->i', edge_u, normal_u)
    valid = np.abs(determinant) > 1e-9
    reciprocal = np.divide(1., determinant, out=np.zeros_like(determinant), where=valid)
    relative = origin-a
    u = np.einsum('ij,ij->i', relative, normal_u)*reciprocal
    normal_v = np.cross(relative, edge_u)
    v = (normal_v @ ray)*reciprocal
    t = np.einsum('ij,ij->i', edge_v, normal_v)*reciprocal
    valid &= (u >= 0) & (v >= 0) & (u+v <= 1) & (t > .01)
    return np.where(valid, t, np.inf)


def bounds_distance(origin, rays, lower, upper):
    direction = np.where(np.abs(rays) < 1e-12, np.copysign(1e-12, rays), rays)
    left, right = (lower-origin)/direction, (upper-origin)/direction
    entry = np.maximum(np.minimum(left, right).max(axis=1), .01)
    exit = np.maximum(left, right).min(axis=1)
    return np.where(exit >= entry, entry, np.inf)


class WorldGeometry:
    def __init__(self, data):
        magic, version, size, metadata_size, kind = struct.unpack_from('<4s4I', data)
        if (magic, version, size, kind) != (b'glTF', 2, len(data), 0x4e4f534a):
            raise ValueError('Expected a GLB 2.0 world export')
        self.document = json.loads(data[20:20+metadata_size])
        self.offset = 28+metadata_size
        block_size, kind = struct.unpack_from('<II', data, self.offset-8)
        if kind != 0x004e4942 or self.offset+block_size != len(data):
            raise ValueError('Expected one embedded geometry buffer')
        self.data = data

    def accessor(self, index, components):
        cell = self.document['accessors'][index]
        view = self.document['bufferViews'][cell['bufferView']]
        if view['buffer'] != 0 or 'sparse' in cell:
            raise ValueError('Expected non-sparse geometry in the world buffer')
        dtype = np.dtype(COMPONENT_TYPES[cell['componentType']])
        stride = view.get('byteStride', dtype.itemsize*components)
        return np.ndarray((cell['count'], components), dtype=dtype, buffer=self.data,
                          offset=self.offset+view.get('byteOffset', 0)+cell.get('byteOffset', 0),
                          strides=(stride, dtype.itemsize))

    def intersections(self, camera, pixels, fov):
        # VRF rotates Source's X/Y/Z axes to Y/Z/X and converts inches to metres.
        origin = np.asarray(camera[:3], dtype=float)[[1,2,0]] * INCH_METERS
        rays = np.array([source_ray(camera, pixel, fov)[[1,2,0]] for pixel in pixels])
        best = [[] for _ in rays]
        d = self.document
        for index in d['scenes'][d.get('scene', 0)]['nodes']:
            node = d['nodes'][index]
            if 'children' in node:
                raise ValueError('World export has unexpected nested nodes')
            if 'mesh' not in node or any(s in node.get('name', '').lower() for s in TOOL_GEOMETRY):
                continue
            placement = np.array(node.get('matrix', np.eye(4).reshape(-1))).reshape(4,4)
            linear, translation = placement[:3,:3], placement[3,:3]
            for primitive_index, primitive in enumerate(d['meshes'][node['mesh']]['primitives']):
                if primitive.get('mode', 4) != 4:
                    continue
                pos_index = primitive['attributes']['POSITION']
                bounds = d['accessors'][pos_index]
                lo, hi = np.array(bounds['min']), np.array(bounds['max'])
                center, radius = (hi+lo)/2@linear+translation, (hi-lo)/2@np.abs(linear)
                possible = np.flatnonzero(np.isfinite(bounds_distance(origin, rays, center-radius, center+radius)))
                if not possible.size:
                    continue
                vertices = self.accessor(pos_index, 3)@linear+translation
                indices = self.accessor(primitive['indices'], 1).reshape(-1,3)
                triangles = vertices[indices]
                for ray_index in possible:
                    distance = intersect_triangles(origin, rays[ray_index], triangles)
                    nearest = int(distance.argmin())
                    if np.isfinite(distance[nearest]):
                        t = float(distance[nearest])
                        pos = (origin + rays[ray_index]*t)[[2,0,1]]/INCH_METERS
                        best[ray_index].append(dict(node=node['name'], primitive=primitive_index,
                                                    distance=t/INCH_METERS, world=pos.tolist()))
        return [sorted(rows, key=lambda hit: hit['distance'])[:5] for rows in best]


def trace(geometry, camera, pixels, fov=90.0):
    with Path(geometry).open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as buffer:
        hits = WorldGeometry(buffer).intersections(camera, pixels, fov)
    return [{'pixel': list(pixel), 'hits': row} for pixel, row in zip(pixels, hits, strict=True)]
