package com.patolojiatlasi.qupath.dzi;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.awt.Color;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicInteger;

import javax.imageio.ImageIO;

import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.Test;

class DziHttpRecoveryTest {

    @Test
    void distinguishesSparseAndFailedTileAndAcceptsLaterSuccessfulRead() throws Exception {
        var bytes = new ByteArrayOutputStream();
        ImageIO.write(new BufferedImage(16, 16, BufferedImage.TYPE_INT_RGB), "png", bytes);
        byte[] tile = bytes.toByteArray();
        byte[] descriptor = """
                <Image Format="png" Overlap="0" TileSize="16">
                  <Size Height="16" Width="16"/>
                </Image>
                """.getBytes(StandardCharsets.UTF_8);
        var attempts = new AtomicInteger();
        var http = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        http.createContext("/slide.dzi", exchange -> {
            try (exchange) {
                exchange.sendResponseHeaders(200, descriptor.length);
                exchange.getResponseBody().write(descriptor);
            }
        });
        http.createContext("/slide_files/4/0_0.png", exchange -> {
            try (exchange) {
                switch (attempts.incrementAndGet()) {
                    case 1 -> exchange.sendResponseHeaders(404, -1);
                    case 2 -> exchange.sendResponseHeaders(503, -1);
                    default -> {
                        exchange.sendResponseHeaders(200, tile.length);
                        exchange.getResponseBody().write(tile);
                    }
                }
            }
        });
        http.start();
        var uri = URI.create("http://127.0.0.1:" + http.getAddress().getPort() + "/slide.dzi?mpp=0.25");
        try (var server = new DziImageServer(uri)) {
            var request = server.getTileRequestManager().getAllTileRequests().iterator().next();
            // Exercise the reader directly so an outer viewer cache cannot serve the sparse tile.
            assertEquals(Color.WHITE.getRGB(), server.readTile(request).getRGB(0, 0));
            IOException failure = assertThrows(IOException.class, () -> server.readTile(request));
            assertTrue(failure.getMessage().contains("503"));
            assertEquals(Color.BLACK.getRGB(), server.readTile(request).getRGB(0, 0));
            assertEquals(Color.BLACK.getRGB(), server.readTile(request).getRGB(0, 0));
            assertEquals(3, attempts.get(), "Only the successful tile should have been cached");
        } finally {
            http.stop(0);
        }
    }
}
