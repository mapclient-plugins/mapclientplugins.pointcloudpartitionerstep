"""
Created: April, 2023

@author: tsalemink
"""
from cmlibs.maths.octree import VolumeOctree
from cmlibs.maths.vectorops import add, sub, dot, magnitude, mult
from cmlibs.utils.zinc.general import ChangeManager
from cmlibs.utils.zinc.region import convert_nodes_to_datapoints
from cmlibs.utils.zinc.scene import scene_create_selection_group
from cmlibs.zinc.context import Context
from cmlibs.zinc.element import Element
from cmlibs.zinc.field import Field, FieldFindMeshLocation
from cmlibs.zinc.result import RESULT_OK


SEARCH_METHOD_MESH = "Mesh"
SEARCH_METHOD_TRIANGLES = "Triangles"
SEARCH_METHODS = [SEARCH_METHOD_MESH, SEARCH_METHOD_TRIANGLES]

# Inverse of the cubic Bernstein basis sampled at xi = 0, 1/3, 2/3, 1. Multiplying samples of a
# polynomial of degree <= 3 at those xi gives its Bezier control points.
_BERNSTEIN_INVERSE = [
    [1.0, 0.0, 0.0, 0.0],
    [-5.0 / 6.0, 3.0, -1.5, 1.0 / 3.0],
    [1.0 / 3.0, -1.5, 3.0, -5.0 / 6.0],
    [0.0, 0.0, 0.0, 1.0],
]


class PointCloudPartitionerModel(object):

    def __init__(self):
        self._point_cloud_coordinates_field = None
        self._mesh_coordinates_field = None
        self._point_cloud_data_points = None
        self._point_selection_group = None
        # Map of data point identifier to (nearest element identifier, distance) for points within the search radius.
        self._point_surface_cache = {}
        self._cached_search_radius = None
        self._mesh = None

        self._context = Context("PointCloudPartitioner")
        self._root_region = self._context.getDefaultRegion()
        self._points_region = self._root_region.createChild("points")
        self._label_region = self._root_region.createChild("label")
        self._surfaces_region = self._root_region.createChild("surfaces")

        self.define_standard_materials()
        self.define_standard_glyphs()

        self._selection_filter = self._create_selection_filter()

    def get_root_region(self):
        return self._root_region

    def get_selection_filter(self):
        return self._selection_filter

    def get_cached_search_radius(self):
        """
        Get the search radius the cached point surface distances were computed with.

        :return: Search radius, or None if there is no cache.
        """
        return self._cached_search_radius

    def reset_point_surface_cache(self):
        """
        Clear the cached nearest element and distance for each data point.
        """
        self._cached_search_radius = None
        self._point_surface_cache = {}

    def get_point_identifiers_near_elements(self, element_identifiers, tolerance):
        """
        Get the identifiers of the data points whose nearest element is one of element_identifiers
        and which are closer than tolerance to it.

        :param element_identifiers: Set of element identifiers.
        :param tolerance: Distance from the surface.
        :return: List of data point identifiers.
        """
        return [identifier for identifier, (element_identifier, distance) in self._point_surface_cache.items()
                if distance < tolerance and element_identifier in element_identifiers]

    def has_volume_mesh(self):
        """
        Whether the surfaces region has 3D elements, so its surfaces can be interior or exterior.
        """
        mesh3d = self._surfaces_region.getFieldmodule().findMeshByDimension(3)
        return mesh3d.getSize() > 0

    def create_exterior_condition(self):
        """
        Create a field that is true on the exterior surfaces of a 3D mesh.
        """
        return self._surfaces_region.getFieldmodule().createFieldIsExterior()

    def mean_element_edge_length(self):
        """
        Get the mean straight-line edge length of the surface mesh elements, or None if it cannot be computed.
        """
        coordinates = self.get_mesh_coordinates()
        if coordinates is None or self._mesh is None:
            return None

        field_cache = coordinates.getFieldmodule().createFieldcache()
        total = 0.0
        count = 0
        element_iterator = self._mesh.createElementiterator()
        element = element_iterator.next()
        while element.isValid():
            pts = _element_corner_points(element, field_cache, coordinates)
            if pts is not None:
                for edge_start, edge_end in _element_edges(pts):
                    total += magnitude(sub(edge_end, edge_start))
                    count += 1
            element = element_iterator.next()

        return total / count if count else None

    def load(self, points_file_location, surface_segmentation_file_location):
        self._points_region.readFile(points_file_location)

        surface_segmentation_field_module = self._surfaces_region.getFieldmodule()
        if surface_segmentation_file_location is not None:
            self._surfaces_region.readFile(surface_segmentation_file_location)
            datapoints = surface_segmentation_field_module.findNodesetByFieldDomainType(Field.DOMAIN_TYPE_DATAPOINTS)
            datapoints.destroyAllNodes()
            # Don't start with a selection that was saved in the surfaces file.
            saved_selection = surface_segmentation_field_module.findFieldByName(".scene_selection").castGroup()
            if saved_selection.isValid():
                saved_selection.clear()

        points_field_module = self._points_region.getFieldmodule()
        points_region_nodes = points_field_module.findNodesetByName("nodes")

        if points_region_nodes.getSize() > 0:
            temp_points_region = self._root_region.createChild("temp_points")
            convert_nodes_to_datapoints(temp_points_region, self._points_region)
            self._root_region.removeChild(self._points_region)
            self._points_region = temp_points_region
            self._points_region.setName("points")

        points_field_module = self._points_region.getFieldmodule()
        self._point_cloud_data_points = points_field_module.findNodesetByName("datapoints")
        self._point_selection_group = scene_create_selection_group(self._points_region.getScene())
        self._mesh = surface_segmentation_field_module.findMeshByDimension(2)

    def get_context(self):
        return self._context

    def get_point_cloud_coordinates(self):
        return self._point_cloud_coordinates_field

    def update_point_cloud_coordinates(self, field_name):
        points_field_module = self._points_region.getFieldmodule()
        self._point_cloud_coordinates_field = points_field_module.findFieldByName(field_name)

    def get_mesh_coordinates(self):
        return self._mesh_coordinates_field

    def update_mesh_coordinates(self, field_name):
        surface_segmentation_field_module = self._surfaces_region.getFieldmodule()
        self._mesh_coordinates_field = surface_segmentation_field_module.findFieldByName(field_name)

    def get_points_region(self):
        return self._points_region

    def get_label_region(self):
        return self._label_region

    def get_surfaces_region(self):
        return self._surfaces_region

    def remove_label_region(self):
        root_region = self._context.getDefaultRegion()
        root_region.removeChild(self._label_region)

    def get_point_selection_group(self):
        return self._point_selection_group

    def get_data_points(self):
        return self._point_cloud_data_points

    def get_mesh(self):
        return self._mesh

    def get_surface_group_names(self):
        """
        Get the names of the groups in the surfaces region that contain surface elements,
        excluding hidden groups whose names start with '.', e.g. .scene_selection.
        """
        field_module = self._surfaces_region.getFieldmodule()
        names = []
        field_iterator = field_module.createFielditerator()
        field = field_iterator.next()
        while field.isValid():
            group = field.castGroup()
            name = field.getName()
            if group.isValid() and not name.startswith('.'):
                mesh_group = group.getMeshGroup(self._mesh)
                if mesh_group.isValid() and mesh_group.getSize() > 0:
                    names.append(name)
            field = field_iterator.next()

        return sorted(names, key=str.casefold)

    def find_surface_group(self, name):
        """
        Get the group field in the surfaces region with the given name, or None if there is none.
        """
        group = self._surfaces_region.getFieldmodule().findFieldByName(name).castGroup()
        return group if group.isValid() else None

    def _create_selection_filter(self):
        m = self._context.getScenefiltermodule()
        # r1 = m.createScenefilterRegion(self._detection_model.get_region())
        # r2 = m.createScenefilterRegion(self._marker_model.get_region())
        o = m.createScenefilterOperatorOr()
        # o.appendOperand(r1)
        # o.appendOperand(r2)
        return o

    def define_standard_glyphs(self):
        """
        Helper method to define the standard glyphs
        """
        glyph_module = self._context.getGlyphmodule()
        glyph_module.defineStandardGlyphs()

    def define_standard_materials(self):
        """
        Helper method to define the standard materials.
        """
        material_module = self._context.getMaterialmodule()
        material_module.defineStandardMaterials()

    def _create_search_mesh_group(self, ignore_identifiers, exterior_only):
        """
        Create a mesh group of the surface elements to search, leaving out ignored elements and,
        if exterior_only is set and the mesh has 3D elements, interior surfaces.
        """
        field_module = self._surfaces_region.getFieldmodule()
        with ChangeManager(field_module):
            group = field_module.createFieldGroup()
            mesh_group = group.createMeshGroup(self._mesh)
            if exterior_only and self.has_volume_mesh():
                mesh_group.addElementsConditional(self.create_exterior_condition())
            else:
                mesh_group.addElementsConditional(field_module.createFieldConstant(1.0))
            for identifier in ignore_identifiers:
                element = self._mesh.findElementByIdentifier(identifier)
                if element.isValid():
                    mesh_group.removeElement(element)

        return group, mesh_group

    def compute_point_surface_distances(self, method, ignore_identifiers, search_radius, exterior_only=True, progress_bar=None):
        """
        For every data point within search_radius of the surface mesh, cache the nearest element
        and the distance to it.

        :param method: SEARCH_METHOD_MESH to find the exact nearest location on the mesh with Zinc, or
            SEARCH_METHOD_TRIANGLES to approximate each element by triangles between its corners.
        :param ignore_identifiers: Identifiers of elements to leave out of the search.
        :param search_radius: Maximum distance from the surface to search.
        :param exterior_only: For a 3D mesh, only search its exterior surfaces.
        :param progress_bar: Optional QProgressDialog.
        :return: True if the computation completed, False if it was cancelled.
        """
        self.reset_point_surface_cache()
        progress = _Progress(progress_bar)

        data_points_identifiers, data_points_location = _get_data_points(self.get_data_points(), self.get_point_cloud_coordinates())
        _search_group, search_mesh_group = self._create_search_mesh_group(ignore_identifiers, exterior_only)
        coordinates = self.get_mesh_coordinates()

        if method == SEARCH_METHOD_TRIANGLES:
            objects = _create_triangle_objects(search_mesh_group, coordinates, progress)
        else:
            objects = _create_element_box_objects(search_mesh_group, coordinates, progress)
        if objects is None:
            return False

        # Populate Octree, bounding both the data points and the mesh so objects subdivide well.
        bb = _bounding_box(data_points_location + [pt for obj in objects for pt in obj.points()])
        octree = VolumeOctree(bb, search_radius)
        progress.start("Rendering in Octree ...", len(objects))
        for i, obj in enumerate(objects):
            octree.insert_object(obj)
            if progress.update(i):
                return False

        progress.start("Finding data point surface ...", len(data_points_location))
        if method == SEARCH_METHOD_TRIANGLES:
            point_surface_map = _find_nearest_triangles(octree, data_points_identifiers, data_points_location, search_radius, progress)
        else:
            point_surface_map = _find_nearest_mesh_locations(octree, self._mesh, coordinates, data_points_identifiers, data_points_location, search_radius, progress)
        if point_surface_map is None:
            return False

        self._point_surface_cache = point_surface_map
        self._cached_search_radius = search_radius
        progress.finish()
        return True


class _Progress:
    """
    Report progress to an optional QProgressDialog about 200 times per stage.
    """

    def __init__(self, progress_bar):
        self._progress_bar = progress_bar
        self._interval = 1
        self._maximum = 0

    def start(self, label, maximum):
        self._maximum = maximum
        self._interval = max(1, maximum // 200)
        if self._progress_bar is not None:
            self._progress_bar.setLabelText(label)
            self._progress_bar.setMaximum(max(1, maximum))
            self._progress_bar.setValue(0)

    def update(self, index):
        """
        :return: True if the user cancelled.
        """
        if self._progress_bar is not None and index % self._interval == 0:
            self._progress_bar.setValue(index)
            return self._progress_bar.wasCanceled()
        return False

    def finish(self):
        if self._progress_bar is not None:
            self._progress_bar.setValue(self._progress_bar.maximum())


def _mesh_group_elements(mesh_group):
    elements = []
    element_iterator = mesh_group.createElementiterator()
    element = element_iterator.next()
    while element.isValid():
        elements.append(element)
        element = element_iterator.next()
    return elements


def _create_triangle_objects(mesh_group, coordinates, progress):
    """
    Create octree objects approximating each element by triangles between its corners.
    Exact for linear triangle meshes such as those from STL files.
    """
    field_cache = coordinates.getFieldmodule().createFieldcache()
    elements = _mesh_group_elements(mesh_group)
    progress.start("Analysing elements ...", len(elements))
    objects = []
    for i, element in enumerate(elements):
        pts = _element_corner_points(element, field_cache, coordinates)
        if pts is not None:
            objects.append(DataObject({"identifier": element.getIdentifier(), "points": pts}))
        if progress.update(i):
            return None
    return objects


def _create_element_box_objects(mesh_group, coordinates, progress):
    """
    Create octree objects for the bounding box of each element.
    """
    field_cache = coordinates.getFieldmodule().createFieldcache()
    elements = _mesh_group_elements(mesh_group)
    progress.start("Bounding elements ...", len(elements))
    objects = []
    for i, element in enumerate(elements):
        box = _element_bounding_box(element, field_cache, coordinates)
        centre = _element_centre_point(element, field_cache, coordinates)
        if box is not None and centre is not None:
            objects.append(ElementBoxObject(element, box, centre))
        if progress.update(i):
            return None
    return objects


def _find_nearest_triangles(octree, identifiers, locations, search_radius, progress):
    point_surface_map = {}
    for i, p in enumerate(locations):
        found = octree.find_object(p)
        if found:
            point_surface_map[identifiers[i]] = (found.identifier(), found.distance(p, search_radius))
        if progress.update(i):
            return None
    return point_surface_map


def _find_nearest_mesh_locations(octree, mesh, coordinates, identifiers, locations, search_radius, progress):
    """
    For each point find the exact nearest location on the elements whose bounding boxes are
    within search_radius, using a Zinc FindMeshLocation field restricted to those elements.
    """
    field_module = coordinates.getFieldmodule()
    with ChangeManager(field_module):
        candidate_group = field_module.createFieldGroup()
        candidate_mesh_group = candidate_group.createMeshGroup(mesh)
        point = field_module.createFieldConstant([0.0] * coordinates.getNumberOfComponents())
        find_location = field_module.createFieldFindMeshLocation(point, coordinates, mesh)
        find_location.setSearchMesh(candidate_mesh_group)
        find_location.setSearchMode(FieldFindMeshLocation.SEARCH_MODE_NEAREST)
        distance_field = field_module.createFieldMagnitude(
            field_module.createFieldSubtract(field_module.createFieldEmbedded(coordinates, find_location), point))
    field_cache = field_module.createFieldcache()

    point_surface_map = {}
    previous_candidates = None
    for i, p in enumerate(locations):
        candidates = octree.find_objects(p)
        if candidates:
            # The nearest element centre gives an upper bound on the nearest distance, so elements
            # whose bounding boxes are further away than that cannot hold the nearest location.
            upper_bound = min(magnitude(sub(p, c.centre())) for c in candidates)
            candidates = [c for c in candidates if c.distance(p, search_radius) <= upper_bound]
            candidate_identifiers = tuple(sorted(c.identifier() for c in candidates))
            # Consecutive points are often close together, so only rebuild the search mesh when it changes.
            if candidate_identifiers != previous_candidates:
                with ChangeManager(field_module):
                    candidate_mesh_group.removeAllElements()
                    for candidate in candidates:
                        candidate_mesh_group.addElement(candidate.element())
                previous_candidates = candidate_identifiers

            point.assignReal(field_cache, p)
            element, _ = find_location.evaluateMeshLocation(field_cache, mesh.getDimension())
            if element.isValid():
                result, distance = distance_field.evaluateReal(field_cache, 1)
                if result == RESULT_OK and distance < search_radius:
                    point_surface_map[identifiers[i]] = (element.getIdentifier(), distance)

        if progress.update(i):
            return None
    return point_surface_map


def _element_corner_points(element, field_cache, coordinates):
    """
    Evaluate the coordinates at the corners of a 2D element, in Zinc local node order:
    3 points for a triangle, 4 for a square. Returns None if the element can't be evaluated.
    """
    shape = element.getShapeType()
    if shape == Element.SHAPE_TYPE_TRIANGLE:
        corners = [[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]
    elif shape == Element.SHAPE_TYPE_SQUARE:
        corners = [[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [1.0, 1.0]]
    else:
        return None

    pts = []
    num_components = coordinates.getNumberOfComponents()
    for xi in corners:
        field_cache.setMeshLocation(element, xi)
        result, value = coordinates.evaluateReal(field_cache, num_components)
        if result != RESULT_OK:
            return None
        pts.append(value)
    return pts


def _element_centre_point(element, field_cache, coordinates):
    """
    Evaluate the coordinates at the centre of a 2D element, or None if it can't be evaluated.
    """
    shape = element.getShapeType()
    xi = [1.0 / 3.0, 1.0 / 3.0] if shape == Element.SHAPE_TYPE_TRIANGLE else [0.5, 0.5]
    field_cache.setMeshLocation(element, xi)
    result, value = coordinates.evaluateReal(field_cache, coordinates.getNumberOfComponents())
    return value if result == RESULT_OK else None


def _element_bounding_box(element, field_cache, coordinates):
    """
    Get a bounding box guaranteed to contain a 2D element.

    For a square element whose coordinates are at most cubic in each xi direction (linear and
    quadratic Lagrange, cubic Lagrange and cubic Hermite), sampling 4 x 4 points gives the
    polynomial exactly; converting the samples to the Bezier control net bounds the element by
    the convex hull property. A triangle element is bounded by its corners, which is exact
    for linear triangles.
    """
    shape = element.getShapeType()
    if shape == Element.SHAPE_TYPE_TRIANGLE:
        pts = _element_corner_points(element, field_cache, coordinates)
        return None if pts is None else _bounding_box(pts)
    if shape != Element.SHAPE_TYPE_SQUARE:
        return None

    num_components = coordinates.getNumberOfComponents()
    samples = [[None] * 4 for _ in range(4)]
    for i in range(4):
        for j in range(4):
            field_cache.setMeshLocation(element, [i / 3.0, j / 3.0])
            result, value = coordinates.evaluateReal(field_cache, num_components)
            if result != RESULT_OK:
                return None
            samples[i][j] = value

    # control[a][b] = sum_i sum_j M[a][i] * samples[i][j] * M[b][j]
    m = _BERNSTEIN_INVERSE
    rows = [[[sum(m[a][i] * samples[i][j][c] for i in range(4)) for c in range(num_components)]
             for j in range(4)] for a in range(4)]
    control_points = [[sum(m[b][j] * rows[a][j][c] for j in range(4)) for c in range(num_components)]
                      for a in range(4) for b in range(4)]
    return _bounding_box(control_points)


def _bounding_box(points):
    minimum = [min(c) for c in zip(*points)]
    maximum = [max(c) for c in zip(*points)]
    return [minimum, maximum]


def _element_edges(pts):
    """
    Edges of a linear triangle (3 points) or bilinear quad (4 points, Zinc local node order).
    """
    if len(pts) == 4:
        return [(pts[0], pts[1]), (pts[1], pts[3]), (pts[3], pts[2]), (pts[2], pts[0])]
    if len(pts) == 3:
        return [(pts[0], pts[1]), (pts[1], pts[2]), (pts[2], pts[0])]
    return []


def _element_triangles(pts):
    """
    Triangles covering a linear triangle (3 points) or, approximately, a bilinear quad (4 points).
    """
    if len(pts) == 4:
        return [(pts[0], pts[1], pts[3]), (pts[0], pts[3], pts[2])]
    return [(pts[0], pts[1], pts[2])]


def _point_triangle_distance(p, a, b, c):
    """
    Distance from point p to the closest point on triangle a, b, c.
    From Ericson, Real-Time Collision Detection, closest point on triangle to point.
    """
    ab = sub(b, a)
    ac = sub(c, a)
    ap = sub(p, a)
    d1 = dot(ab, ap)
    d2 = dot(ac, ap)
    if d1 <= 0.0 and d2 <= 0.0:
        return magnitude(ap)

    bp = sub(p, b)
    d3 = dot(ab, bp)
    d4 = dot(ac, bp)
    if d3 >= 0.0 and d4 <= d3:
        return magnitude(bp)

    vc = d1 * d4 - d3 * d2
    if vc <= 0.0 <= d1 and d3 <= 0.0:
        v = d1 / (d1 - d3)
        return magnitude(sub(p, add(a, mult(ab, v))))

    cp = sub(p, c)
    d5 = dot(ab, cp)
    d6 = dot(ac, cp)
    if d6 >= 0.0 and d5 <= d6:
        return magnitude(cp)

    vb = d5 * d2 - d1 * d6
    if vb <= 0.0 <= d2 and d6 <= 0.0:
        w = d2 / (d2 - d6)
        return magnitude(sub(p, add(a, mult(ac, w))))

    va = d3 * d6 - d5 * d4
    if va <= 0.0 <= (d4 - d3) and (d5 - d6) >= 0.0:
        w = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return magnitude(sub(p, add(b, mult(sub(c, b), w))))

    den = va + vb + vc
    if den == 0.0:
        # Degenerate triangle with all edge tests failing; fall back to the nearest vertex.
        return min(magnitude(ap), magnitude(bp), magnitude(cp))

    v = vb / den
    w = vc / den
    return magnitude(sub(p, add(a, add(mult(ab, v), mult(ac, w)))))


def _get_data_points(data_points_group, coordinate_field):
    field_module = coordinate_field.getFieldmodule()
    field_cache = field_module.createFieldcache()
    num_components = coordinate_field.getNumberOfComponents()
    points = []
    identifiers = []
    with ChangeManager(field_module):
        node_iterator = data_points_group.createNodeiterator()
        node = node_iterator.next()
        while node.isValid():
            field_cache.setNode(node)
            result, value = coordinate_field.evaluateReal(field_cache, num_components)
            if result == RESULT_OK:
                identifiers.append(node.getIdentifier())
                points.append(value)
            node = node_iterator.next()

    return identifiers, points


class DataObject:

    def __init__(self, data):
        self._data = data
        self._triangles = _element_triangles(data["points"])

    def identifier(self):
        return self._data["identifier"]

    def points(self):
        return self._data["points"]

    def distance(self, pt, tol):
        """
        Distance from pt to the closest point on this element.
        The caller compares the result with tol.
        """
        return min(_point_triangle_distance(pt, *t) for t in self._triangles)


class ElementBoxObject:
    """
    Octree object for the bounding box of an element.
    """

    def __init__(self, element, box, centre):
        self._element = element
        self._identifier = element.getIdentifier()
        self._box = box
        self._centre = centre

    def identifier(self):
        return self._identifier

    def element(self):
        return self._element

    def centre(self):
        """
        A point on the element.
        """
        return self._centre

    def points(self):
        return self._box

    def distance(self, pt, tol):
        """
        Distance from pt to the bounding box, 0.0 if inside. A lower bound on the distance to the element.
        """
        lower, upper = self._box
        return magnitude([max(lower[i] - pt[i], 0.0, pt[i] - upper[i]) for i in range(len(pt))])
