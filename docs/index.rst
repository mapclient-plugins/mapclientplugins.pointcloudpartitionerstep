Point Cloud Partitioner Step
============================

Overview
--------

The **Point Cloud Partitioner** step is an interactive plugin for the MAP-Client.

This tool takes a `Zinc` compatible point-cloud EX file as an input and provides a GUI that gives the user a number of tools
to help separate these points into groups. The **Point Cloud Partitioner** step outputs another `Zinc` compatible EX file with the
points separated into groups defined by the user.

Optionally, the step can also take a `Zinc` mesh, which enables selecting the points that lie near a surface of that mesh. The mesh can be a
triangle surface mesh, for example one converted from an STL file, or a `Zinc` scaffold, including 3D scaffolds whose surfaces are defined
by mesh groups.

Specification
-------------

Information on this plugin's specifications is available :ref:`here <mcp-pointcloudpartitioner-specification>`.

Configuration
-------------

Information on this plugin's configuration is available :ref:`here <mcp-pointcloudpartitioner-configuration>`.

Workflow Setup
--------------

Information on setting up a workflow with this plugin can be found :ref:`here <mcp-pointcloudpartitioner-workflow-setup>`.

Instructions
------------

When the tool loads for the first time you should see something like the image displayed in :numref:`fig-point-cloud-partitioner-initial`.

.. _fig-point-cloud-partitioner-initial:

.. figure:: _images/point-cloud-partitioner-initial.png
   :figwidth: 100%
   :align: center

   **Point Cloud Partitioner** user interface just after loading.

Coordinates
^^^^^^^^^^^

The coordinate fields used for the point-cloud and the mesh are chosen automatically: a field named `coordinates` is used if there is one,
otherwise the first coordinate field found. They can be changed with the `Points Coordinates Field` and `Mesh Coordinates Field`
combo-boxes in the `Coordinates` section. Make sure both fields describe the same space. For example, a scaffold may have both
`coordinates` and a material field such as `body coordinates`, and only one of these will line up with the point-cloud.

Display Settings
^^^^^^^^^^^^^^^^

The `Display Settings` section controls what is shown in the scene:

* `Surfaces` and `Points` show or hide the mesh surfaces and the point-cloud.
* `Point Size` sets the size of the points. If the points appear too small or aren't initially visible, try increasing this value.
* `Exterior surfaces only` shows only the outer surfaces of a 3D mesh, hiding the faces between its elements. This option also limits the
  surfaces searched when selecting points near a surface (see :ref:`advanced-selection`). It is only available when the mesh has 3D
  elements.
* `Surface Group` shows only the surfaces in the chosen mesh group, for example ``left hand skin epidermis outer surface`` in a body
  scaffold. Choose `---` to show all surfaces. Only groups that contain surfaces are listed.

Selection
^^^^^^^^^

The scene viewer currently has two modes: `View` and `Selection` - indicated by the text in the bottom left of the view window. `View` mode
is activated by default and allows the user to change the position of the scene items with the mouse. `Selection` mode can be activated by
holding the **S** key on the keyboard. The user can select a single item at a time with the left mouse button or drag a selection box over
all the items they wish to select.

What is selected is set by the `Selection Type` combo box in the `Selection` section:

* `Points` selects points of the point-cloud.
* `Whole Surfaces` selects mesh surfaces, used for selecting the points near a surface (see :ref:`advanced-selection`).
* `Surface Sections` selects individual mesh elements, used for removing sections of the mesh (see :ref:`removing-surface-sections`).

There are multiple different methods for selecting items in the scene - indicated by the `Selection Mode` combo box in the `Selection`
section. These modes include `Exclusive`, `Additive` and `Intersection`. `Exclusive` mode is selected by default and will clear all
previously selected items each time the user makes a new selection. `Additive` mode will add all selected items to the current selection
each time the user selects a new set of items. `Intersection` mode will select all items in the current selection box only if they were
already selected.

The `Invert Selection` button selects all the points that are not currently selected, and deselects those that are.

See :ref:`advanced-selection` for information on: selecting points associated with a specific mesh surface, and separating point groups into
subsets.

Grouping Points
^^^^^^^^^^^^^^^

To create a new point group click the `Create Group` button in the `Group Points` section. This will add a new label to the
`Group Points` section of the GUI, as well as a `sel.` button to select all points already assigned to that group.
The group name defined in the label can be changed at any time and will be used to identify the group when
it is written to the output file. Each point group is automatically assigned a display colour.

It is also possible to manually re-order the group list items in the `Group Points` section by dragging and dropping the items to the
desired locations. Doing so will re-assign the display colour assigned to each of the groups. In the case where a set of points is contained
by multiple point groups, the group closest to the top of the list will be displayed "in front" of any other groups containing those points.

Once you have selected the points you wish to group, simply select the desired point group in the `Group Points` section
and click `Add Selected Points to Group`. Points can be removed from a group again by selecting them and clicking
`Remove Selected Points from Group`. If you wish to remove a point group entirely, select it and click `Delete Group`.

Note that the buttons to add or remove points from a group will be disabled if there aren't any points selected. Similarly, the button to
delete a point group will only be available if the user has selected a group from the list.

.. _advanced-selection:

Advanced Selection
^^^^^^^^^^^^^^^^^^

This section describes how to select and group all points near a given mesh surface, as well as how the user can partition a
group of points into smaller subsets.

Selecting points near a surface
"""""""""""""""""""""""""""""""

If the plugin additionally imports a `Zinc` mesh, it is possible to select all points that lie near a surface of that mesh. To achieve
this, change the `Selection Type` to `Whole Surfaces` and select the surface that you wish to find points near. Picking a surface with a
click, or by dragging a selection box over part of it, selects the whole surface:

* If a `Surface Group` is chosen in the `Display Settings` section, the whole surface is all of the surfaces currently shown for that group.
  This is the usual way to work with a scaffold: choose the group, then click any part of it.
* If the `Surface Group` is `---`, the whole surface is the connected surface containing the element picked. This suits meshes made up of
  separate surfaces, such as a triangle mesh converted from an STL file.

:numref:`fig-point-cloud-partitioner-surface-selection` shows one of the inner surfaces of a mesh selected.

.. _fig-point-cloud-partitioner-surface-selection:

.. figure:: _images/point-cloud-partitioner-surface-selection.png
   :figwidth: 100%
   :align: center

   **Point Cloud Partitioner** with a mesh surface selected.

Once the surface has been selected, click `Select Points on Surface` under the `Selection` section to select the points near it. Note that
this button will be disabled if there is no surface currently selected.

Finding which surface each point is nearest to can take a while for a large point-cloud or mesh, so the plugin does this once and stores the
result. The following controls in the `Selection` section manage this:

* `Search Method` chooses how the distance from each point to the mesh is found:

  * `Mesh` finds the exact nearest location on the mesh elements. It works for any mesh, including curved scaffold elements, and is the
    default.
  * `Triangles` treats each element as flat triangles between its corners. This is exact for triangle meshes, such as those converted from
    STL files, but only approximate for curved elements, where it can be off by a large amount.

* `Max Search Distance` is how far from the mesh to look for points. Points further away than this are never selected. When a mesh is loaded
  for the first time, it defaults to three times the mean element edge length. A larger value takes longer to compute.
* `Compute` finds the nearest surface and the distance to it for every point within the max search distance. You don't have to press it:
  `Select Points on Surface` computes the distances first if they are missing or out of date. Press it if you prefer to wait for the
  computation before you start selecting.
* The status line below the controls shows the max search distance the stored distances were computed for, or notes that they need
  computing again.

The stored distances are discarded, and computed again when next needed, if you change the `Search Method`, the `Max Search Distance`,
`Exterior surfaces only`, either coordinate field, or the removed surface sections.

The `Surface-Point Tolerance` spin-box determines how close a point has to be to the selected surface to be selected. It cannot be larger
than the `Max Search Distance`. Changing it does not require the distances to be computed again, so different tolerances can be tried
quickly.

Each point belongs only to the surface it is nearest to. A point between two surfaces is selected with the nearer one, even if it is within
the tolerance of both. For a 3D mesh with `Exterior surfaces only` set, only the exterior surfaces are searched. Note that the exterior of a
hollow scaffold includes its inner surface as well as its outer surface. Points closer to the inner surface belong to it, not to an outer
surface group such as the skin.

:numref:`fig-point-cloud-partitioner-surface-points` illustrates what the scene should look like once the points on a surface have been
selected. Note that the surfaces visibility has been disabled.

.. _fig-point-cloud-partitioner-surface-points:

.. figure:: _images/point-cloud-partitioner-surface-points.png
   :figwidth: 100%
   :align: center

   **Point Cloud Partitioner** with the points on a mesh surface selected.

Using these steps the user can separate the point-cloud into distinct groups corresponding with the surfaces of the mesh input as in
:numref:`fig-point-cloud-partitioner-points-grouped`:

.. _fig-point-cloud-partitioner-points-grouped:

.. figure:: _images/point-cloud-partitioner-points-grouped.png
   :figwidth: 100%
   :align: center

   **Point Cloud Partitioner** with points separated into mesh surface groups.

.. _removing-surface-sections:

Removing surface sections
"""""""""""""""""""""""""

Parts of the mesh can be removed so that they are ignored when searching for points near a surface. Change the `Selection Type` to
`Surface Sections`, select the elements to remove, and click `Delete Selected Surface Section`. The removed elements are hidden and are not
searched.

Each removal is added to the `Delete History` combo box. Choosing an earlier entry in the history restores the sections removed after it, and
`--` restores the whole mesh. Deleting a new section while an earlier entry is chosen discards the later entries.

Partitioning a group into subsets
"""""""""""""""""""""""""""""""""

Finally, the `Intersection` selection mode can be used on an existing selection if the user wishes to separate a group of points into
subsets.

Continuing from the previous step, you can select all points in an existing group by pressing the group's associated `sel.` button. Once
you have selected the group of points you want to partition, change the `Selection Mode` to `Intersection` and drag a selection box over
only the subset of points you wish to remain selected:

.. _fig-point-cloud-partitioner-selecting:

.. figure:: _images/point-cloud-partitioner-selecting.png
   :figwidth: 100%
   :align: center

   **Point Cloud Partitioner** with a subset of a point group being selected.

These points can then be assigned to a new point group as usual, or further partitioned into subsets.

Finishing
^^^^^^^^^

Clicking the `Done` button will output the point cloud along with its groups to a `Zinc` EX file and will execute any additional workflow
steps connected to the **Point Cloud Partitioner** step. The point groups will be labeled in the output file with the names defined in the
`Group Points` section of the GUI.

The step also saves its settings alongside the output: the point size, the surface-point tolerance, the max search distance, the search
method, the exterior surfaces option, the chosen surface group, and the removed surface sections. These are restored the next time the step
is run. If the input point-cloud has not changed since the last run, the step loads its previous output, so the point groups created
earlier are kept and can be edited further.
