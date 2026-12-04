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
from cmlibs.zinc.field import Field
from cmlibs.zinc.result import RESULT_OK


class PointCloudPartitionerModel(object):

    def __init__(self):
        self._point_cloud_coordinates_field = None
        self._mesh_coordinates_field = None
        self._point_cloud_data_points = None
        self._point_selection_group = None
        self._surface_index_field = None
        self._surface_distance_field = None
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
        Clear the cached nearest surface index and distance for each data point.
        The cache fields are undefined on the data points so they are not written out.
        """
        self._cached_search_radius = None
        if self._surface_index_field is None:
            return

        data_points = self.get_data_points()
        field_module = self._surface_index_field.getFieldmodule()
        with ChangeManager(field_module):
            node_template = data_points.createNodetemplate()
            node_template.undefineField(self._surface_index_field)
            node_template.undefineField(self._surface_distance_field)
            node_iterator = data_points.createNodeiterator()
            node = node_iterator.next()
            while node.isValid():
                node.merge(node_template)
                node = node_iterator.next()

    def create_points_near_surface_condition(self, surface_index, tolerance):
        """
        Create a field that is true for data points whose nearest surface is surface_index
        and which are within tolerance of it. Data points without a cached surface are false.
        """
        field_module = self._surface_index_field.getFieldmodule()
        with ChangeManager(field_module):
            on_surface = field_module.createFieldEqualTo(self._surface_index_field,
                                                         field_module.createFieldConstant(surface_index))
            within_tolerance = field_module.createFieldLessThan(self._surface_distance_field,
                                                                field_module.createFieldConstant(tolerance))
            return field_module.createFieldAnd(on_surface, within_tolerance)

    def mean_element_edge_length(self):
        """
        Get the mean edge length of the surface mesh elements, or None if it cannot be computed.
        """
        _, element_points, _ = _transform_mesh_to_list_form(self._mesh, self.get_mesh_coordinates(), [])
        total = 0.0
        count = 0
        for pts in element_points:
            for edge_start, edge_end in _element_edges(pts):
                total += magnitude(sub(edge_end, edge_start))
                count += 1

        return total / count if count else None

    def load(self, points_file_location, surface_segmentation_file_location):
        self._points_region.readFile(points_file_location)

        surface_segmentation_field_module = self._surfaces_region.getFieldmodule()
        if surface_segmentation_file_location is not None:
            self._surfaces_region.readFile(surface_segmentation_file_location)
            datapoints = surface_segmentation_field_module.findNodesetByFieldDomainType(Field.DOMAIN_TYPE_DATAPOINTS)
            datapoints.destroyAllNodes()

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

    def compute_point_surface_distances(self, connected_sets, ignore_identifiers, search_radius, progress_bar=None):
        """
        For every data point within search_radius of the surface mesh, cache the index of the
        connected set containing the nearest element and the distance to it.

        :param connected_sets: List of sets of element identifiers, one per connected surface.
        :param ignore_identifiers: Identifiers of elements to leave out of the search.
        :param search_radius: Maximum distance from the surface to search.
        :param progress_bar: Optional QProgressDialog.
        :return: True if the computation completed, False if it was cancelled.
        """
        self.reset_point_surface_cache()

        data_points = self.get_data_points()
        point_coordinate_field = self.get_point_cloud_coordinates()
        data_points_identifiers, data_points_location = _get_data_points(data_points, point_coordinate_field)
        num_data_points = len(data_points_location)

        element_identifiers, element_points, element_data = _transform_mesh_to_list_form(self._mesh, self.get_mesh_coordinates(), ignore_identifiers, progress_bar)
        if element_identifiers is None:
            return False
        num_elements = len(element_identifiers)

        update_indexes = {}
        if progress_bar is not None:
            update_interval = max(1, num_elements // 200)
            update_indexes = set([i for i in range(update_interval)] + [i for i in range(update_interval, num_elements, update_interval)])
            progress_bar.setValue(0)
            progress_bar.setLabelText("Rendering in Octree ...")
            progress_bar.setMaximum(num_elements)

        connected_surface_map = {c: i for i, k in enumerate(connected_sets) for c in k}

        # Populate Octree, bounding both the data points and the mesh so objects subdivide well.
        bb = _bounding_box(data_points_location + [pt for pts in element_points for pt in pts])
        o = VolumeOctree(bb, search_radius)
        for i, t in enumerate(element_points):
            if len(t) < 3 or element_identifiers[i] not in connected_surface_map:
                continue
            obj = DataObject({
                "identifier": element_identifiers[i],
                "surface": connected_surface_map[element_identifiers[i]],
                "points": t,
            })
            o.insert_object(obj)
            if i in update_indexes:
                progress_bar.setValue(i)
                if progress_bar.wasCanceled():
                    return False

        if progress_bar is not None:
            progress_bar.setValue(num_elements)

        if progress_bar is not None:
            update_interval = max(1, num_data_points // 200)
            update_indexes = set([i for i in range(update_interval)] + [i for i in range(update_interval, num_data_points, update_interval)])
            progress_bar.setValue(0)
            progress_bar.setLabelText("Finding data point surface ...")
            progress_bar.setMaximum(num_data_points)

        data_point_surface_map = {}
        for i, p in enumerate(data_points_location):
            found = o.find_object(p)
            if found:
                data_point_surface_map[data_points_identifiers[i]] = (found.surface(), found.distance(p, search_radius))

            if i in update_indexes:
                progress_bar.setValue(i)
                if progress_bar.wasCanceled():
                    return False

        field_module = point_coordinate_field.getFieldmodule()
        with ChangeManager(field_module):
            if self._surface_index_field is None:
                self._surface_index_field = field_module.createFieldFiniteElement(1)
                self._surface_distance_field = field_module.createFieldFiniteElement(1)

            datapoint_template = data_points.createNodetemplate()
            datapoint_template.defineField(self._surface_index_field)
            datapoint_template.defineField(self._surface_distance_field)

            point_cache = field_module.createFieldcache()
            for identifier, (surface_index, distance) in data_point_surface_map.items():
                point_datapoint = data_points.findNodeByIdentifier(identifier)
                point_datapoint.merge(datapoint_template)
                point_cache.setNode(point_datapoint)
                self._surface_index_field.assignReal(point_cache, surface_index)
                self._surface_distance_field.assignReal(point_cache, distance)

        self._cached_search_radius = search_radius

        if progress_bar is not None:
            progress_bar.setValue(num_data_points)

        return True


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


def _transform_mesh_to_list_form(mesh, mesh_field, ignore_identifiers, progress_bar=None):
    element_iterator = mesh.createElementiterator()
    element = element_iterator.next()
    element_data = []
    element_nodes = []
    element_identifiers = []
    identifier_index_map = {}

    field_module = mesh_field.getFieldmodule()

    update_indexes = {}
    if progress_bar is not None:
        field_group = field_module.createFieldGroup()
        mesh_group = field_group.getOrCreateMeshGroup(mesh)
        mesh_group.addElementsConditional(mesh_field)
        num_elements = mesh_group.getSize()
        update_interval = max(1, num_elements // 200)
        update_indexes = set([i for i in range(update_interval)] + [i for i in range(update_interval, num_elements, update_interval)])
        progress_bar.setLabelText("Analysing elements ...")
        progress_bar.setMaximum(num_elements)
        progress_bar.setValue(0)

    field_cache = field_module.createFieldcache()
    num_components = mesh_field.getNumberOfComponents()
    count = 0
    with ChangeManager(field_module):
        while element.isValid():
            element_identifier = element.getIdentifier()
            eft = element.getElementfieldtemplate(mesh_field, -1)
            local_node_count = eft.getNumberOfLocalNodes()
            node_identifiers = []
            for index in range(local_node_count):
                node = element.getNode(eft, index + 1)
                field_cache.setNode(node)
                result, value = mesh_field.evaluateReal(field_cache, num_components)
                if result == RESULT_OK:
                    node_identifiers.append(value)

            identifier_index_map[element_identifier] = len(element_identifiers)
            element_identifiers.append(element_identifier)
            element_nodes.append(node_identifiers)

            if count in update_indexes:
                progress_bar.setValue(count)
                if progress_bar.wasCanceled():
                    return None, None, None
            count += 1
            element = element_iterator.next()

    for ignore_identifier in sorted(ignore_identifiers, reverse=True):
        index = identifier_index_map[ignore_identifier]
        del element_identifiers[index]
        del element_nodes[index]

    return element_identifiers, element_nodes, element_data


class DataObject:

    def __init__(self, data):
        self._data = data
        self._triangles = _element_triangles(data["points"])

    def identifier(self):
        return self._data["identifier"]

    def points(self):
        return self._data["points"]

    def surface(self):
        return self._data["surface"]

    def distance(self, pt, tol):
        """
        Distance from pt to the closest point on this element.
        The caller compares the result with tol.
        """
        return min(_point_triangle_distance(pt, *t) for t in self._triangles)
