package com.patolojiatlasi.qupath.autoview;

import static org.junit.jupiter.api.Assertions.assertEquals;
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
    void compatibilityBridgeUsesLegacyStoreApi() throws Exception {
        BufferedImage image = new BufferedImage(4, 4, BufferedImage.TYPE_INT_RGB);
        RegionRequest request = RegionRequest.createInstance("compat", 1.0, 0, 0, 4, 4, 0, 0);
        assertSame(image, AutoviewSweep.cachedTileCompat(new LegacyStore(image), null, request));
    }

    @Test
    void compatibilityBridgeUsesModernCacheApi() throws Exception {
        BufferedImage image = new BufferedImage(4, 4, BufferedImage.TYPE_INT_RGB);
        RegionRequest request = RegionRequest.createInstance("compat", 1.0, 0, 0, 4, 4, 0, 0);
        assertSame(image, AutoviewSweep.cachedTileCompat(new ModernStore(image), null, request));
    }

    public static final class LegacyStore {
        private final BufferedImage image;
        LegacyStore(BufferedImage image) { this.image = image; }
        public BufferedImage getCachedTile(ImageServer<BufferedImage> server, RegionRequest request) {
            return image;
        }
    }

    public static final class ModernStore {
        private final ModernCache cache;
        ModernStore(BufferedImage image) { this.cache = new ModernCache(image); }
        public ModernCache getCache() { return cache; }
    }

    public static final class ModernCache {
        private final BufferedImage image;
        ModernCache(BufferedImage image) { this.image = image; }
        public BufferedImage getIfPresent(RegionRequest request) { return image; }
    }
}
