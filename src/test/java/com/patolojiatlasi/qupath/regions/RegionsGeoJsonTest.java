package com.patolojiatlasi.qupath.regions;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.StringReader;
import java.util.List;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.stream.JsonReader;
import com.google.gson.stream.JsonToken;
import org.junit.jupiter.api.Test;
import org.locationtech.jts.geom.Polygon;

import qupath.lib.geom.Point2;
import qupath.lib.objects.PathObject;
import qupath.lib.objects.PathObjects;
import qupath.lib.objects.classes.PathClass;
import qupath.lib.regions.ImagePlane;
import qupath.lib.roi.ROIs;
import qupath.lib.roi.interfaces.ROI;

class RegionsGeoJsonTest {

    @Test
    void rejectsInvalidExportCalibrationRatherThanSilentlyOmittingIt() {
        for (double mpp : new double[] {0.0, -0.0, -1.0, Double.NaN,
                Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY}) {
            var error = assertThrows(IllegalArgumentException.class,
                    () -> RegionsGeoJson.toGeoJson(List.of(), "case/HE", 200, 100, mpp),
                    "MPP: " + mpp);
            assertTrue(error.getMessage().contains("MPP"));
        }
    }

    @Test
    void rejectsInvalidCalibrationInBothImportAndConversion() {
        for (String literal : List.of("0", "-0.0", "-1", "1e309", "-1e309", "1e-4000",
                "NaN", "Infinity", "-Infinity", "\"NaN\"", "\"Infinity\"", "\"0.25\"",
                "true", "[]", "{}")) {
            var imported = assertThrows(IllegalArgumentException.class,
                    () -> RegionsGeoJson.fromGeoJson(geoJsonWithMpp(literal), null), literal);
            var converted = assertThrows(IllegalArgumentException.class,
                    () -> RegionsGeoJson.fromAtlasRegionsJson(atlasWithMpp(literal)), literal);
            assertTrue(imported.getMessage().contains("MPP"), literal);
            assertTrue(converted.getMessage().contains("MPP"), literal);
        }
    }

    @Test
    void keepsAbsentOrNullCalibrationUnknown() {
        String exported = RegionsGeoJson.toGeoJson(List.of(), "case/HE", 200, 100, null);
        assertFalse(JsonParser.parseString(exported).getAsJsonObject()
                .getAsJsonObject("atlas").has("mpp"));
        assertNull(RegionsGeoJson.fromGeoJson(exported, null).mpp());
        assertNull(RegionsGeoJson.fromGeoJson(geoJsonWithMpp("null"), null).mpp());
        assertNull(RegionsGeoJson.fromGeoJson(
                "{\"type\":\"FeatureCollection\",\"features\":[]}", null).mpp());
        for (String source : List.of(atlasWithMpp("null"),
                "{\"format\":\"atlas-regions/1\",\"regions\":[]}")) {
            String converted = RegionsGeoJson.fromAtlasRegionsJson(source);
            assertFalse(JsonParser.parseString(converted).getAsJsonObject()
                    .getAsJsonObject("atlas").has("mpp"));
            assertNull(RegionsGeoJson.fromGeoJson(converted, null).mpp());
        }
    }

    @Test
    void acceptsAllFinitePositiveCalibrationWithoutAnArbitraryRange() throws Exception {
        for (double mpp : new double[] {Double.MIN_VALUE, 0.25, Double.MAX_VALUE}) {
            String exported = RegionsGeoJson.toGeoJson(List.of(), "case/HE", 200, 100, mpp);
            try (var reader = new JsonReader(new StringReader(exported))) {
                reader.setLenient(false);
                reader.skipValue();
                assertEquals(JsonToken.END_DOCUMENT, reader.peek());
            }
            assertEquals(Double.valueOf(mpp), RegionsGeoJson.fromGeoJson(exported, null).mpp());
            String converted = RegionsGeoJson.fromAtlasRegionsJson(atlasWithMpp(Double.toString(mpp)));
            assertEquals(Double.valueOf(mpp), RegionsGeoJson.fromGeoJson(converted, null).mpp());
        }
    }

    private static String geoJsonWithMpp(String literal) {
        return "{\"type\":\"FeatureCollection\",\"atlas\":{\"mpp\":" + literal + "},\"features\":[]}";
    }

    private static String atlasWithMpp(String literal) {
        return "{\"format\":\"atlas-regions/1\",\"mpp\":" + literal + ",\"regions\":[]}";
    }

    @Test
    void exportsAFeatureCollectionWithSlideMetadataAndStableIdentity() {
        PathObject annotation = PathObjects.createAnnotationObject(
                ROIs.createRectangleROI(10.25, 20.5, 30.75, 40.25, ImagePlane.getDefaultPlane()));
        annotation.setName("Tümör | Tumour");
        annotation.setPathClass(PathClass.fromString("Tumor"));

        String json = RegionsGeoJson.toGeoJson(List.of(annotation), "case/HE", 2048, 2048, 0.25);
        JsonObject root = JsonParser.parseString(json).getAsJsonObject();
        assertEquals("FeatureCollection", root.get("type").getAsString());
        assertEquals(2048, root.getAsJsonObject("atlas").getAsJsonObject("size")
                .get("width").getAsInt());
        JsonObject feature = root.getAsJsonArray("features").get(0).getAsJsonObject();
        assertEquals(annotation.getID().toString(), feature.get("id").getAsString());
        assertEquals("Tümör | Tumour", feature.getAsJsonObject("properties")
                .get("name").getAsString());
        assertEquals("Tumor", feature.getAsJsonObject("properties")
                .get("class").getAsString());

        RegionsExport.Parsed restored = RegionsGeoJson.fromGeoJson(json, null);
        assertEquals(2048, restored.width());
        assertEquals(0.25, restored.mpp(), 1e-9);
        assertEquals(annotation.getID(), restored.annotations().get(0).getID());
        assertEquals("Tumor", restored.annotations().get(0).getPathClass().getName());
        assertEquals(10.25, restored.annotations().get(0).getROI().getBoundsX(), 1e-6);
    }

    @Test
    void importsEditedPolygonWithHoleAndFractionalCoordinates() {
        String json = """
                {"type":"FeatureCollection","features":[{"type":"Feature",
                "id":"bdc4bc32-3c16-4748-929b-9714c19714df",
                "properties":{"name":"Delikli bölge | Region with hole","class":"Tumor"},
                "geometry":{"type":"Polygon","coordinates":[
                [[1.25,1.5],[100.5,1.5],[100.5,100.75],[1.25,100.75],[1.25,1.5]],
                [[20.5,20.25],[20.5,40.5],[40.75,40.5],[40.75,20.25],[20.5,20.25]]
                ]}}]}
                """;
        RegionsExport.Parsed parsed = RegionsGeoJson.fromGeoJson(json, null);
        assertEquals(0, parsed.width(), "third-party GeoJSON has no slide size");
        assertEquals(1, parsed.annotations().size());
        PathObject annotation = parsed.annotations().get(0);
        assertEquals("Delikli bölge | Region with hole", annotation.getName());
        assertEquals("Tumor", annotation.getPathClass().getName());
        assertTrue(annotation.getROI().getGeometry() instanceof Polygon);
        assertEquals(1, ((Polygon) annotation.getROI().getGeometry()).getNumInteriorRing());
        assertEquals(1.25, annotation.getROI().getBoundsX(), 1e-6);

        String exported = RegionsGeoJson.toGeoJson(parsed.annotations(), "case/HE",
                2048, 2048, null);
        RegionsExport.Parsed again = RegionsGeoJson.fromGeoJson(exported, null);
        assertTrue(annotation.getROI().getGeometry().equalsTopo(
                again.annotations().get(0).getROI().getGeometry()));
        assertEquals(annotation.getID(), again.annotations().get(0).getID());
        assertFalse(JsonParser.parseString(exported).getAsJsonObject().getAsJsonObject("atlas")
                .has("mpp"));
    }

    @Test
    void preservesAuthoredCoordinatesAndPlanesBeforeAnyJtsNormalization() {
        var points = List.of(new Point2(90.5, 10.25), new Point2(40.75, 50.5),
                new Point2(5.125, 80.875));
        var plane = ImagePlane.getPlaneWithChannel(1, 2, 3);
        assertOrdered("LineString", points, ROIs.createPolylineROI(points, plane));
        assertOrdered("LineString", List.of(points.getFirst(), points.getLast()),
                ROIs.createLineROI(90.5, 10.25, 5.125, 80.875, plane));
        assertOrdered("MultiPoint", points, ROIs.createPointsROI(points, plane));
        assertOrdered("Point", List.of(points.getLast()), ROIs.createPointsROI(5.125, 80.875, plane));
    }

    private void assertOrdered(String type, List<Point2> expected, ROI source) {
        PathObject annotation = PathObjects.createAnnotationObject(source);
        String json = RegionsGeoJson.toGeoJson(List.of(annotation), "case/HE", 200, 100, null);
        JsonObject geometry = JsonParser.parseString(json).getAsJsonObject()
                .getAsJsonArray("features").get(0).getAsJsonObject().getAsJsonObject("geometry");
        assertEquals(type, geometry.get("type").getAsString());
        var plane = geometry.getAsJsonObject("plane");
        assertEquals(1, plane.get("c").getAsInt());
        assertEquals(2, plane.get("z").getAsInt());
        assertEquals(3, plane.get("t").getAsInt());

        ROI restored = RegionsGeoJson.fromGeoJson(json, ImagePlane.getDefaultPlane())
                .annotations().getFirst().getROI();
        assertEquals(source.getImagePlane(), restored.getImagePlane());
        var coords = geometry.getAsJsonArray("coordinates");
        var vertices = restored.getAllPoints();
        assertEquals(expected.size(), vertices.size());
        assertEquals("Point".equals(type) ? 2 : expected.size(), coords.size());
        for (int i = 0; i < expected.size(); i++) {
            var pair = "Point".equals(type) ? coords : coords.get(i).getAsJsonArray();
            assertEquals(expected.get(i).getX(), pair.get(0).getAsDouble(), 1e-12);
            assertEquals(expected.get(i).getY(), pair.get(1).getAsDouble(), 1e-12);
            assertEquals(expected.get(i).getX(), vertices.get(i).getX(), 1e-12);
            assertEquals(expected.get(i).getY(), vertices.get(i).getY(), 1e-12);
        }
    }

    @Test
    void retainsSeparateLinePartsAndPlanesOnComplexGeometry() {
        String json = """
                {"type":"FeatureCollection","features":[{"type":"Feature",
                "geometry":{"type":"MultiLineString","plane":{"c":1,"z":2,"t":3},
                "coordinates":[[[90,10],[40,50]],[[25,56],[5,80]]]}},
                {"type":"Feature","geometry":{"type":"Polygon","plane":{"c":2,"z":4,"t":1},
                "coordinates":[[[1,1],[11,1],[11,11],[1,1]]]}}]}
                """;
        var parsed = RegionsGeoJson.fromGeoJson(json, null);
        String exported = RegionsGeoJson.toGeoJson(parsed.annotations(), "case/HE", 200, 100, null);
        var again = RegionsGeoJson.fromGeoJson(exported, null).annotations();
        var lines = again.getFirst().getROI();
        assertEquals(2, lines.getGeometry().getNumGeometries());
        assertEquals(2, lines.getGeometry().getGeometryN(0).getNumPoints());
        assertEquals(2, lines.getGeometry().getGeometryN(1).getNumPoints());
        assertEquals(ImagePlane.getPlaneWithChannel(1, 2, 3), lines.getImagePlane());
        assertEquals(ImagePlane.getPlaneWithChannel(2, 4, 1), again.getLast().getROI().getImagePlane());
    }

    @Test
    void acceptsThirdPartyCoordinatesButRejectsMalformedOrderedShapes() {
        String template = """
                {"type":"FeatureCollection","features":[{"type":"Feature",
                "geometry":{"type":"%s","coordinates":%s}}]}
                """;
        var fallback = ImagePlane.getPlane(1, 4);
        var parsed = RegionsGeoJson.fromGeoJson(template.formatted("Point", "[4,8]"), fallback);
        assertEquals(fallback, parsed.annotations().getFirst().getROI().getImagePlane());
        for (String invalid : List.of("[[4,8]]", "[[4,8],[0]]", "[[4,8],[1e309,0]]", "[[4,8],[null,0]]"))
            assertThrows(IllegalArgumentException.class, () -> RegionsGeoJson.fromGeoJson(
                    template.formatted("LineString", invalid), null));
    }

    @Test
    void rejectsInvalidFeatureGeometryInsteadOfSilentlyDroppingIt() {
        assertThrows(IllegalArgumentException.class,
                () -> RegionsGeoJson.fromGeoJson("{\"type\":\"FeatureCollection\",\"features\":[{\"type\":\"Feature\"}]}", null));
        assertThrows(IllegalArgumentException.class,
                () -> RegionsGeoJson.fromGeoJson("{\"type\":\"Feature\",\"geometry\":null}", null));
    }

    @Test
    void rejectsDuplicateUuidsBeforeAddingAnnotations() {
        String id = "bdc4bc32-3c16-4748-929b-9714c19714df";
        String feature = "{\"type\":\"Feature\",\"id\":\"" + id
                + "\",\"geometry\":{\"type\":\"Polygon\",\"coordinates\":[[[0,0],[5,0],[5,5],[0,0]]]}}";
        String json = "{\"type\":\"FeatureCollection\",\"features\":[" + feature + "," + feature + "]}";
        assertThrows(IllegalArgumentException.class, () -> RegionsGeoJson.fromGeoJson(json, null));
    }

    @Test
    void convertsPublishedRegionsWithoutChangingFractionalCoordinatesOrHoles() {
        String atlas = """
                {"format":"atlas-regions/1","slide":"case/HE",
                 "size":{"width":2048,"height":2048},"mpp":0.25,
                 "regions":[{"id":"bdc4bc32","uuid":"bdc4bc32-3c16-4748-929b-9714c19714df",
                 "label_tr":"Delikli bölge","label_en":"Region with hole",
                 "geometry":{"type":"Polygon","coordinates":[
                 [[1.123456789,2.5],[100.5,2.5],[100.5,100.75],[1.123456789,2.5]],
                 [[20.5,20.25],[20.5,40.5],[40.75,20.25],[20.5,20.25]]
                 ]}}]}
                """;
        JsonObject originalGeometry = JsonParser.parseString(atlas).getAsJsonObject()
                .getAsJsonArray("regions").get(0).getAsJsonObject().getAsJsonObject("geometry");
        JsonObject converted = JsonParser.parseString(RegionsGeoJson.fromAtlasRegionsJson(atlas))
                .getAsJsonObject();
        assertEquals("FeatureCollection", converted.get("type").getAsString());
        assertEquals(2048, converted.getAsJsonObject("atlas").getAsJsonObject("size")
                .get("width").getAsInt());
        JsonObject feature = converted.getAsJsonArray("features").get(0).getAsJsonObject();
        assertEquals(originalGeometry, feature.getAsJsonObject("geometry"));
        assertEquals("Delikli bölge | Region with hole",
                feature.getAsJsonObject("properties").get("name").getAsString());
    }

    @Test
    void convertsBoundingBoxOnlyRegionToPolygon() {
        String atlas = """
                {"format":"atlas-regions/1","regions":[
                  {"id":"aabbccdd","label_tr":"Kutu","x":10,"y":20,"width":30,"height":40}
                ]}
                """;
        JsonObject feature = JsonParser.parseString(RegionsGeoJson.fromAtlasRegionsJson(atlas))
                .getAsJsonObject().getAsJsonArray("features").get(0).getAsJsonObject();
        assertEquals("Polygon", feature.getAsJsonObject("geometry").get("type").getAsString());
        assertEquals(40, feature.getAsJsonObject("geometry").getAsJsonArray("coordinates")
                .get(0).getAsJsonArray().get(1).getAsJsonArray().get(0).getAsInt());
    }
}
