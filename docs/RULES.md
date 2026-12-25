# The rules

Each rule is a mistake that gives a wrong map and no error message. `tellgis explain SAT101` prints the same text.

- **error:** Stop: nothing should be computed until it is settled.
- **warning:** Handle it, and report it with the result.
- **trap:** Easy to get wrong. tellgis says how to avoid it.

Know one that is missing? See [CONTRIBUTING.md](../CONTRIBUTING.md): a rule starts as a real case.

<!-- Generated from skills/tellgis/scripts/rules.json by tools/build_site.py: edit that file instead. -->

## Sentinel-2 reflectance

### SAT101

**Offset already applied, but still declared** (trap)

- **What happens:** Earth Search's sentinel-2-l2a mirror has already subtracted the 0.1 offset from its values, while its metadata still declares that offset. Code that follows the declared scale and offset subtracts it a second time.
- **On your map:** Every band is 0.1 too low. NDVI goes up and bare ground starts to look vegetated.
- **What to do:** Read earthsearch:boa_offset_applied first. If it is true, reflectance = value x 0.0001.

### SAT102

**Offset that has to be subtracted** (trap)

- **What happens:** Since processing baseline 04.00 (25 January 2022), Sentinel-2 level 2A files store reflectance + 0.1. Older recipes only multiply by 0.0001.
- **On your map:** Every band is 0.1 too high. Indices shrink towards zero, and a series that crosses January 2022 drops with nothing changing on the ground.
- **What to do:** reflectance = value x 0.0001 - 0.1, with the scale and offset read from the metadata.

### SAT103

**Formula assumed: no metadata** (warning)

- **What happens:** The files have no metadata. The date says the offset should be there, but an export or a mirror may already have applied it.
- **On your map:** If the assumption is wrong, every band is off by 0.1 and nothing looks odd.
- **What to do:** Ask where the files come from, or get item.json or MTD_MSIL2A.xml. Otherwise state the assumption in the report.

### SAT104

**Formula unknown** (error)

- **What happens:** There is no metadata, the date does not settle it, and the pixels fit both formulas.
- **On your map:** Any index computed now has an even chance of being wrong.
- **What to do:** Find out where the files come from before computing anything.

### SAT105

**The pixels contradict the formula** (error)

- **What happens:** With the formula the metadata or the date suggests, dark pixels come out as negative reflectance.
- **On your map:** The offset is probably already in the values, so applying it again skews every index.
- **What to do:** Check where the files come from. If an export or a mirror applied the offset, use value x 0.0001.

### SAT106

**Reflectance too low: offset probably subtracted twice** (warning)

- **What happens:** The visible bands are close to zero, or partly zero or negative, over land.
- **On your map:** An earlier step probably subtracted the offset twice. The indices look plausible and are wrong.
- **What to do:** Go back to the raw files and redo the conversion. Ignore this only where the area is mostly water.

## Landsat

### SAT201

**Band numbers depend on the satellite** (trap)

- **What happens:** Red and near infrared are B4 and B5 on Landsat 8 and 9, but B3 and B4 on Landsat 4 to 7.
- **On your map:** With the wrong pair, NDVI is computed from the wrong bands and still falls between -1 and 1.
- **What to do:** Map the bands scene by scene, from the satellite in the product id.

### SAT202

**Satellite unknown** (error)

- **What happens:** Nothing in the names, metadata or bands says which Landsat made the scene.
- **On your map:** Red and near infrared cannot be identified, so any index is a guess.
- **What to do:** Find the product id or the _MTL file.

### SAT203

**Landsat generations mixed in one folder** (warning)

- **What happens:** The folder holds both Landsat 8/9 and Landsat 4-7 scenes.
- **On your map:** Band numbers differ, and the sensors measure slightly different reflectance: a change of satellite can look like a change on the ground.
- **What to do:** Map bands per scene. For a trend, harmonise the sensors or show it on each one alone.

### SAT204

**Landsat 7 stripes** (warning)

- **What happens:** Since 31 May 2003 Landsat 7 images have wedge-shaped gaps, because its scan line corrector failed.
- **On your map:** Read as zeros, the gaps pull every mean and area towards zero.
- **What to do:** Treat them as nodata, and report how much of the area was missing.

### SAT205

**Two sets of factors in the same metadata file** (trap)

- **What happens:** The _MTL file of a level 2 product also lists the level 1 factors, under the same key names.
- **On your map:** The level 1 factors give top-of-atmosphere numbers that do not belong to these files.
- **What to do:** For SR_ files, read the group LEVEL2_SURFACE_REFLECTANCE_PARAMETERS.

### SAT206

**Level 1: not surface reflectance** (warning)

- **What happens:** These bands are level 1, measured at the top of the atmosphere.
- **On your map:** Haze and sun angle stay in the values, so dates and sensors cannot be compared directly.
- **What to do:** Use the level 2 product (L2SP) for any comparison.

### SAT207

**Collection 1 and Collection 2 mixed** (warning)

- **What happens:** The two collections use different scale factors (0.0001 against 0.0000275 - 0.2).
- **On your map:** Raw values from the two cannot be compared, and one formula cannot serve both.
- **What to do:** Convert each to reflectance with its own factors, or download everything in Collection 2.

### SAT208

**The pixels contradict the Landsat formula** (error)

- **What happens:** With the documented formula, the reflectance falls outside what land can reflect.
- **On your map:** The files are not what their names say, or the formula was already applied.
- **What to do:** Find out where the files come from before computing anything.

### SAT209

**Surface temperature is in kelvin** (trap)

- **What happens:** ST_ bands need value x 0.00341802 + 149, which gives kelvin.
- **On your map:** Raw values or kelvin reported as degrees Celsius.
- **What to do:** Convert to kelvin, then subtract 273.15.

### SAT210

**Implausible surface temperature** (error)

- **What happens:** The median temperature is outside what the Earth's surface reaches.
- **On your map:** The wrong formula, or a file that is not surface temperature.
- **What to do:** Check how the file was made.

## Clouds

### SAT301

**Clouds, and no mask band** (warning)

- **What happens:** Part of the scene looks like cloud, and the folder has no mask to remove it.
- **On your map:** Clouds are averaged in as if they were ground. Over vegetation, NDVI drops.
- **What to do:** Get the mask band (SCL or QA_PIXEL). Otherwise mask with the estimate and say so: it misses thin cloud and shadow.

### SAT302

**No mask band: thin cloud cannot be ruled out** (warning)

- **What happens:** There is no mask band, and the simple haze test finds little or cannot run.
- **On your map:** Thin cloud and shadows may still be in the scene.
- **What to do:** Look at a natural colour composite, or get the mask band.

### SAT303

**Clouds or shadows to mask** (warning)

- **What happens:** The mask band marks part of the scene as cloud or shadow.
- **On your map:** Averaged as they are, they change means, class areas and trends.
- **What to do:** Exclude the pixels the mask marks, and report the share removed.

### SAT304

**Most of the scene is masked** (warning)

- **What happens:** The mask removes at least half of the pixels.
- **On your map:** The result rests on whatever was left, which may not represent the area.
- **What to do:** Take another date, or report how few pixels the result rests on.

## Files

### SAT401

**No valid pixel** (error)

- **What happens:** Every pixel is nodata, or the study area falls outside the image.
- **On your map:** There is nothing to compute.
- **What to do:** Check that the image covers the area.

### SAT402

**Some files have a date, others do not** (warning)

- **What happens:** The folder mixes files with and without a date in their names.
- **On your map:** Bands from different dates may be combined into one index.
- **What to do:** Check that the files belong together.

## Coordinates and distances

### GIS101

**Distances in degrees** (error)

- **What happens:** The layer is in latitude and longitude, so a length of 1 is one degree, about 111 km.
- **On your map:** A 500 m buffer becomes 500 degrees, a slope is close to vertical everywhere, an area is a tiny number.
- **What to do:** Reproject to the local UTM zone or national grid first, then measure.

### GIS102

**Measuring in Web Mercator** (error)

- **What happens:** EPSG:3857, the system of web maps, stretches distances as you move away from the equator.
- **On your map:** In Morocco, distances come out about 1.2 times and areas about 1.4 times too large. In Paris, areas are 2.3 times too large.
- **What to do:** Reproject to the local UTM zone or national grid before any distance, buffer or area.

### GIS103

**No coordinate system** (error)

- **What happens:** The file does not say which coordinate system its numbers are in.
- **On your map:** QGIS draws it somewhere, often on top of nothing, and every overlay comes back empty.
- **What to do:** Find the system with the data's source and assign it. Assigning is not reprojecting.

### GIS104

**The layers do not meet** (error)

- **What happens:** Two layers that should cover the same place are far apart: latitude and longitude swapped, or a wrong coordinate system.
- **On your map:** The tool runs and returns an empty or zero result.
- **What to do:** Compare the two extents. Swap X and Y, or assign the right system.

## Tables and joins

### GIS201

**Keys that almost match** (error)

- **What happens:** The keys differ only by leading zeros, spaces or capitals: 01 became 1 when the table went through a spreadsheet.
- **On your map:** The rows stay empty and look like places with no data.
- **What to do:** Clean the key on both sides (same length, same type), then join again.

### GIS202

**Rows with no match** (warning)

- **What happens:** Some rows of the layer are not in the table.
- **On your map:** They are empty after the join. Read as zeros, they pull every total and mean down.
- **What to do:** List them, decide with the user, and show them as no data.

### GIS203

**Repeated keys** (warning)

- **What happens:** A key appears more than once in the table, and a one-to-one join keeps the first row only.
- **On your map:** Totals are too small, with nothing to show it.
- **What to do:** Add the rows up by key first, or ask which one is right.

### GIS204

**Rows without coordinates** (warning)

- **What happens:** Some rows of the table have no usable coordinates: empty cells, or decimal commas read as text.
- **On your map:** They are missing from the map and from every count.
- **What to do:** Fix the coordinates, or say how many rows were left out.

## Shapes, areas and counts

### GIS301

**Invalid shapes** (warning)

- **What happens:** A polygon's border crosses itself or doubles back.
- **On your map:** Overlays skip it or measure it wrong, depending on the tool.
- **What to do:** Run Fix geometries, then check that the total area has not changed.

### GIS302

**Areas that do not add up** (error)

- **What happens:** The parts of an area make more or less than the whole.
- **On your map:** Overlaps are counted twice, or a piece was lost in the overlay.
- **What to do:** Dissolve what overlaps, fix invalid shapes, or name the part that is not covered.

### GIS303

**Points not counted once** (warning)

- **What happens:** The zones count more or fewer points than there are.
- **On your map:** Points outside every zone are lost, and points in overlapping zones count twice.
- **What to do:** Look at the leftover points, and report how many there are.

## Rasters and terrain

### GIS401

**Classes blended by resampling** (error)

- **What happens:** A class raster was reprojected or resized with an averaging method.
- **On your map:** Between water (1) and forest (3) appears a line of towns (2) that does not exist.
- **What to do:** Use nearest neighbour for classes. Keep bilinear or cubic for measurements.

### GIS402

**Watershed cut by the edge** (warning)

- **What happens:** The basin reaches the edge of the elevation model.
- **On your map:** Its area is too small: the rest of it lies outside the file.
- **What to do:** Use a larger elevation model and run it again.

### GIS403

**Outlet beside the stream** (warning)

- **What happens:** Almost nothing drains to the point given.
- **On your map:** The basin is a few pixels instead of a valley.
- **What to do:** Move the point onto the stream, or raise the snapping distance.

### GIS404

**Zones with too few pixels** (warning)

- **What happens:** A zone is small compared with the pixels.
- **On your map:** Its mean rests on a handful of values, or is empty.
- **What to do:** Use a finer raster, merge the small zones, or leave them out and say so.

## Maps

### GIS501

**A total shown as a shade** (warning)

- **What happens:** Zones of different sizes are coloured by a raw count.
- **On your map:** The map mostly shows which zones are large.
- **What to do:** Divide by the area or the population, or use symbols that grow with the count.

### GIS502

**Classes nobody can tell apart** (error)

- **What happens:** All the classes are drawn in one colour, because the colour ramp was not found, or the legend rounds them to the same numbers.
- **On your map:** The map or its legend shows no difference between zones, and nothing says why.
- **What to do:** Use a built-in ramp such as QgsColorBrewerColorRamp, and enough decimals in the legend.

### GIS503

**A north arrow or logo that is not there** (warning)

- **What happens:** The picture's path does not exist on this computer.
- **On your map:** The map is exported with a gap where the arrow should be.
- **What to do:** Point the picture to a file that exists, and keep logos in the project folder.
