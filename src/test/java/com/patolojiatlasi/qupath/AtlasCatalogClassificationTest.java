package com.patolojiatlasi.qupath;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;

import org.junit.jupiter.api.Test;

/**
 * Verifies clinical category classification in {@link AtlasCatalog#normalizeCategory}
 * and bundled {@code catalog.json} metadata integrity.
 */
class AtlasCatalogClassificationTest {

    @Test
    void salivaryMascClassifiesAsHeadAndNeckEvenWithoutOrganMetadata() {
        assertEquals("Head & neck", AtlasCatalog.normalizeCategory(
                "", "", "mammary analogue secretory carcinoma of salivary gland",
                "mammary-analogue-secretory-carcinoma"));
        assertEquals("Head & neck", AtlasCatalog.normalizeCategory(
                "", "", "mammary analogue secretory carcinoma",
                "mammary-analogue-secretory-carcinoma"));
        assertEquals("Breast", AtlasCatalog.normalizeCategory(
                "", "", "breast lobular carcinoma", "breast-lobular-carcinoma"));
        assertEquals("Breast", AtlasCatalog.normalizeCategory(
                "", "", "mammary ductal carcinoma", "mammary-ductal-carcinoma"));
    }

    @Test
    void neuroendocrineAndCsfCasesDoNotMisclassifyAsNeuropathology() {
        assertEquals("Cytopathology", AtlasCatalog.normalizeCategory(
                "", "", "Neuroendocrine Tumor Cytology", "neuroendocrine-cytology"));
        assertEquals("Endocrine", AtlasCatalog.normalizeCategory(
                "", "", "Well-differentiated neuroendocrine tumor", "neuroendocrine-tumor"));
        assertEquals("Cytopathology", AtlasCatalog.normalizeCategory(
                "", "", "Breast Carcinoma Metastasis in Cerebrospinal Fluid",
                "CSF-breast-carcinoma-metastasis"));
        assertEquals("Cytopathology", AtlasCatalog.normalizeCategory(
                "", "", "CSF metastasis", "CSF-metastasis"));
        assertEquals("Cytopathology", AtlasCatalog.normalizeCategory(
                "", "", "PDAC Cytology", "PDAC-cytology"));
    }

    @Test
    void genuineNeuropathologyCasesRemainNeuropathology() {
        assertEquals("Neuropathology", AtlasCatalog.normalizeCategory(
                "neuro", "", "High Grade Glioma Squash", "high-grade-glioma-squash"));
        assertEquals("Neuropathology", AtlasCatalog.normalizeCategory(
                "neuropathology", "brain", "Glioblastoma", "glioblastoma"));
        assertEquals("Neuropathology", AtlasCatalog.normalizeCategory(
                "", "", "Spinal cord ependymoma", "spinal-cord-ependymoma"));
        assertEquals("Neuropathology", AtlasCatalog.normalizeCategory(
                "", "", "Meningioma Bone Infiltration", "meningioma-bone-infiltration"));
    }

    @Test
    void bundledCatalogFixesClinicalMisclassificationsAndMetadata() {
        List<AtlasCase> cases = AtlasCatalog.loadBundled();
        assertTrue(!cases.isEmpty(), "bundled catalog must load");

        for (AtlasCase c : cases) {
            if ("mammary-analogue-secretory-carcinoma".equals(c.getReponame())) {
                assertEquals("Head & neck", c.getCategory(), "MASC must not land in Breast");
            } else if ("neuroendocrine-cytology".equals(c.getReponame())) {
                assertEquals("Cytopathology", c.getCategory());
            } else if ("CSF-breast-carcinoma-metastasis".equals(c.getReponame())
                    || "CSF-metastasis".equals(c.getReponame())) {
                assertEquals("Cytopathology", c.getCategory());
            } else if ("acute-appendicitis".equals(c.getReponame())) {
                assertEquals("Gastrointestinal", c.getCategory());
                assertNotEquals("soft tissue", c.getSpeciality().toLowerCase(java.util.Locale.ROOT));
            }
        }
    }
}
