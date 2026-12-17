package com.patolojiatlasi.qupath.autoview;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;

import java.awt.image.BufferedImage;

import org.junit.jupiter.api.Test;

import qupath.lib.images.servers.ImageServer;
import qupath.lib.regions.RegionRequest;

class AutoviewSweepCompatibilityTest {

    @Test
    void probeRequestClampsToSlideAndPreservesPlane() {
        RegionRequest request = AutoviewSweep.createProbeRequest(
                "compat", 100, 80, 3, 4, 2.0,
                5.0, 5.0, 40.0, 30.0, 2, 3);
        assertEquals(0, request.getX());
        assertEquals(0, request.getY());
        assertEquals(25, request.getWidth());
        assertEquals(20, request.getHeight());
        assertEquals(2, request.getZ());
        assertEquals(3, request.getT());
        assertEquals(2.0, request.getDownsample(), 1e-12);
    }

    @Test
    void probeRequestRejectsNoIntersectionAndInvalidPlane() {
        assertNull(AutoviewSweep.createProbeRequest(
                "compat", 100, 80, 1, 1, 1.0,
                -100.0, -100.0, 20.0, 20.0, 0, 0));
        assertNull(AutoviewSweep.createProbeRequest(
                "compat", 100, 80, 1, 1, 1.0,
                50.0, 40.0, 20.0, 20.0, 1, 0));
    }

    @Test
    void rejectsNonFiniteProbeCoordinatesAndSize() {
        assertNull(AutoviewSweep.createProbeRequest(
                "compat", 100, 80, 1, 1, 1.0,
                Double.NaN, 20, 40, 30, 0, 0));
        assertNull(AutoviewSweep.createProbeRequest(
                "compat", 100, 80, 1, 1, 1.0,
                30, 20, Double.POSITIVE_INFINITY, 30, 0, 0));
    }

    @Test
    void unsupportedStoresDisablePacing() {
        assertNull(AutoviewSweep.bindTileLookup(new Object(), null));
        assertNull(AutoviewSweep.bindTileLookup(new Gui(null), null));
        assertNull(AutoviewSweep.bindTileLookup(new Gui(new Object()), null));
    }

    @Test
    void resolvesOncePerSweepAndTracksMissesRecoveryAndEviction() throws Exception {
        var cache = new ModernCache();
        var modern = new ModernStore(cache);
        for (var store : new Object[] {new LegacyStore(cache), modern}) {
            var gui = new Gui(store);
            var lookup = AutoviewSweep.bindTileLookup(gui, null);
            assertNotNull(lookup);
            var request = RegionRequest.createInstance("compat", 1.0, 0, 0, 4, 4, 0, 0);
            var other = RegionRequest.createInstance("compat", 1.0, 4, 0, 4, 4, 0, 0);
            cache.request = request;
            double speed = 1.0;
            for (int frame = 0; frame < 30; frame++) {
                assertNull(lookup.cached(request));
                speed = AutoviewPacing.speedFactor(0, speed, 1.0 / 60);
            }
            assertEquals(0, speed);
            cache.image = new BufferedImage(4, 4, BufferedImage.TYPE_INT_RGB);
            for (int frame = 0; frame < 30; frame++) {
                assertSame(cache.image, lookup.cached(request));
                assertNull(lookup.cached(other));
                speed = AutoviewPacing.speedFactor(1, speed, 1.0 / 60);
            }
            assertEquals(1, speed);
            cache.image = null;
            assertNull(lookup.cached(request));
            assertEquals(1, gui.binds);
        }
        assertEquals(1, modern.binds);
    }

    @Test
    void maskCacheKeyInvalidatesOnSensitivityPlaneOrPathChange() {
        AutoviewSweep.clearMaskCache();
        try {
            int[] argb = new int[4 * 4];
            java.util.Arrays.fill(argb, 0xFFFFFFFF);
            argb[5] = 0xFF802060;
            TissueMask mask = TissueMask.fromThumbnail(argb, 4, 4, 400, 400, 4, 0.50);

            var keyDefault = AutoviewSweep.MaskCacheKey.of("slide://A", 0.50, 0, 0);
            AutoviewSweep.putCachedMask(keyDefault, mask);

            assertSame(mask, AutoviewSweep.getCachedMask(
                    AutoviewSweep.MaskCacheKey.of("slide://A", 0.50, 0, 0)));
            // Sensitivity slider change on the same slide must miss the cache.
            assertNull(AutoviewSweep.getCachedMask(
                    AutoviewSweep.MaskCacheKey.of("slide://A", 1.00, 0, 0)));
            assertNull(AutoviewSweep.getCachedMask(
                    AutoviewSweep.MaskCacheKey.of("slide://A", 0.55, 0, 0)));
            // Different Z/T plane or slide path must also miss.
            assertNull(AutoviewSweep.getCachedMask(
                    AutoviewSweep.MaskCacheKey.of("slide://A", 0.50, 1, 0)));
            assertNull(AutoviewSweep.getCachedMask(
                    AutoviewSweep.MaskCacheKey.of("slide://A", 0.50, 0, 1)));
            assertNull(AutoviewSweep.getCachedMask(
                    AutoviewSweep.MaskCacheKey.of("slide://B", 0.50, 0, 0)));
            // Invalid keys return null cleanly.
            assertNull(AutoviewSweep.MaskCacheKey.of(null, 0.50, 0, 0));
            assertNull(AutoviewSweep.MaskCacheKey.of("slide://A", Double.NaN, 0, 0));
        } finally {
            AutoviewSweep.clearMaskCache();
        }
    }

    public static final class Gui {
        private final Object store;
        private int binds;
        Gui(Object store) { this.store = store; }
        public Object getImageRegionStore() { binds++; return store; }
    }

    public static final class LegacyStore {
        private final ModernCache cache;
        LegacyStore(ModernCache cache) { this.cache = cache; }
        public BufferedImage getCachedTile(ImageServer<BufferedImage> server, RegionRequest request) {
            return cache.getIfPresent(request);
        }
    }

    public static final class ModernStore {
        private final ModernCache cache;
        private int binds;
        ModernStore(ModernCache cache) { this.cache = cache; }
        public ModernCache getCache() { binds++; return cache; }
    }

    public static final class ModernCache {
        private BufferedImage image;
        private RegionRequest request;
        public BufferedImage getIfPresent(RegionRequest key) {
            return key.equals(request) ? image : null;
        }
    }
}
