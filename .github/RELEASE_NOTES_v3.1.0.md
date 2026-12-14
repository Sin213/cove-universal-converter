# Cove Universal Converter 3.1.0 - MP4 Compression Preset

## What's new

- Choose **Compress MP4 (lossy, CRF 28)** in **Outputs / Presets** and click
  **Apply preset** to queue MP4 output for idle rows whose source format supports
  it and mark them **Pending**. Then click **Batch Convert All** to write the
  compressed MP4. The preset encodes video as H.264 when the source has a video
  stream and audio as AAC with a 128 kbps target when audio is present. The
  encode is lossy and can reduce quality, and file size savings vary by source
  and encoder. Already-compressed files may stay the same size or grow. The
  preset produces MP4 only and offers no target-size mode or archive, image, or
  PDF compression.

## Changed

- The README documents the preset's automatic encoder selection
  (`encoder_pref="auto"`). It uses NVIDIA NVENC when the H.264 encoder passes a
  live probe, then tries AMD AMF, with CPU (`libx264`) as the fallback. CPU
  encoding uses CRF 28 and the `medium` preset. NVENC uses preset `p5` with
  CQ 28, and AMF uses `balanced` quality with quantizers set to 28.

## Fixed

- Keep the bottom action-row buttons readable at compact window sizes.

## Packaging compatibility

Runtime and package versions are 3.1.0. Dependency pins are unchanged. Linux
and Windows artifacts must be built and validated on their own platforms before
release.

The Linux source test run passed 636 tests and 114 subtests.
