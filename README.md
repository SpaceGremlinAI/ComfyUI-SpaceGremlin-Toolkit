# 🌌 ComfyUI SpaceGremlin Toolkit

A comprehensive, modular suite of custom nodes designed for **ComfyUI** to optimize, automate, and build high-fidelity workflows — including dynamic character sheet generation, alpha channel handling, list processing, and batch control.

---

## ✨ Features & Architecture Highlights

* **Native Python List Handling**: Fully compatible with `INPUT_IS_LIST = True` for granular image-by-image manipulation without tensor constraint issues.
* **Studio-Grade Character Sheets**: Complete dynamic prompt & layout pipeline for character turnarounds, expression sheets, and multi-angle shots.
* **GPU-Accelerated Alpha Channel Suite**: Demuxing, remuxing, padding, cropping, and compositing with full PyTorch acceleration and color validation.
* **Interactive UI Extensions**: WebSocket-synchronized frame pickers, comparison tools, and pause controls.

---

## 🛠️ Complete Node Reference

### 🎬 Character Sheet & Prompting
* **`Sheet Prompt - Dynamic Shots (SpaceGremlin)`** (`SheetsDynamicPrompt`)  
  Generates multi-section prompts (`subject_definitions`, `summary`, `retention_analysis`, `detailed_description`) with live frame timing, shot tags, and optional multilines section overrides.
* **`Sheets Shot Config (SpaceGremlin)`** (`SpaceGremlinSheetsConfig`)  
  Configures custom shot parameters for multi-angle character reference sheets.
* **`Sheet Layout Splitter (SpaceGremlin)`** (`SpaceGremlinSheetLayout`)  
  Splits and formats incoming image sets into optimized character sheet grid structures.

---

### 🎨 Transparency & Alpha Channel Tools
* **`Flatten Alpha Background (SpaceGremlin)`** (`SpaceGremlinFlattenAlpha`)  
  Composites transparent images onto solid color backgrounds using PyTorch GPU blending with strict Hex-code validation.
* **`Demux Alpha (SpaceGremlin)`** (`DemuxAlpha`)  
  Extracts the alpha channel mask from an RGBA image.
* **`Remux Alpha (SpaceGremlin)`** (`RemuxAlpha`)  
  Recombines a standalone mask back into an RGB image as an alpha channel.
* **`Custom Transparent Padding (SpaceGremlin)`** (`CustomTransparentPadding`)  
  Pads images with transparent margins.
* **`Conditional Alpha Crop (SpaceGremlin)`** (`ConditionalAlphaCrop`)  
  Automatically crops transparent padding around subjects based on alpha threshold bounding boxes.
* **`Resize And Pad - Transparent (SpaceGremlin)`** (`SpaceGremlinResizeAndPad`)  
  Resizes and pads transparent images while maintaining accurate aspect ratios.
* **`Stitch Images - Transparent (SpaceGremlin)`** (`SpaceGremlinStitchImages`)  
  Stitches multiple transparent images side-by-side or stacked cleanly.
* **`Hex To Color Value (SpaceGremlin)`** (`HexToColorValue`)  
  Converts Hex color strings into normalized RGB/RGBA color vectors.

---

### 🧩 LoRA
* **`LoRA Loader (SpaceGremlin)`** (`SpaceGremlinLoraLoader`)  
  Any number of LoRAs in one node, no settings panel. Each row has the file, trigger words with their separator, the strength, and separate MODEL and CLIP switches (CLIP off by default). Drag rows to reorder. Outputs the model, the clip and the joined triggers.

---

### 🎞️ Video
* **`Video Output (SpaceGremlin)`** (`SpaceGremlinVideoOutput`)  
  Saves frames or a VIDEO with sound, using the encoders shipped with ComfyUI (no external ffmpeg).
  * *Playback*: MP4 in H.264, H.265 or AV1 with AAC sound, NVIDIA or CPU encoding, CRF, VBR or CBR.
  * *Editing*: ProRes MOV (LT, 422, HQ, 4444) with PCM sound, readable by DaVinci Resolve on Linux.
  * *Save* writes on every run, *Preview* only shows a quick copy. In both cases **Save this video** writes the last result again with other settings, from the original frames, without generating again.
  * Any folder, filename tokens (`%date:yyyy-MM-dd%`, `%counter%`, `%width%`, `%height%`, `%fps%`, `%frames%`), never overwrites.

---

### 🖼️ Interactive Selection & Preview UI
* **`Ref Image Optimizer (SpaceGremlin)`** (`RefImageOptimizer`)  
  Reference image rack for MiniMax H3 Ref2V: import, select (up to 9), reorder, and output every image in multiples of a chosen number (32 by default) at its exact ratio. Each image is tagged *Subject* (RMBG cutout, tight crop, white padding) or *Scene* (keeps its background, trimmed inward, no bars). Background removal requires [ComfyUI-RMBG](https://github.com/1038lab/ComfyUI-RMBG).
* **`First Last Optimizer (SpaceGremlin)`** (`FirstLastOptimizer`)  
  Derives the video size from the first image: closest ratio in multiples of a chosen number (32 by default) under a megapixel cap, then a minimal centered crop. Import one or two images directly on the node, drag one onto the other to swap them. Outputs first/last frames, width and height for MiniMax H3 Image to Video.
* **`Ref + First Last Optimizer (SpaceGremlin)`** (`SpaceGremlinImageOptimizer`)  
  Both nodes above behind one image rack, with a switch between *References* and *First / Last*. Each mode keeps its own selection. First and Last use the outputs of the first two references. Also holds the video settings: aspect ratio (References mode, like the Resolution Selector; First / Last takes it from the image), megapixels and duration (in seconds, output as a MiniMax H3 frame count at 24 fps), with the resulting size shown on the node. The `is_first_last` output gives the switch position, to drive Switch nodes.
* **`Frame Picker & Grid Inspector (SpaceGremlin)`** (`SpaceGremlinFramePicker`)  
  Interactive WebSocket-based UI for selecting frames from a sequence, featuring dynamic range validation (5–7 frames), keyboard shortcuts (`Escape`, `S`), audio cues, and full-screen previewing.
* **`Image Compare & Select (SpaceGremlin)`** (`ImageCompareSelector`)  
  Side-by-side comparison node to filter and output preferred images.
* **`Pause / Control Selector (SpaceGremlin)`** (`PauseControl`)  
  Execution control node to pause workflows for manual review or selection.

---

### 📋 List Manipulation & Batching
* **`Add Image To List (SpaceGremlin)`** (`AddImageToList`)  
  Appends single or multiple images into a unified Python list.
* **`List Split at Index (SpaceGremlin)`** (`SpaceGremlinListSplitAtIndex`)  
  Partitions Python lists at a specific target index.
* **`List Select Items (SpaceGremlin)`** (`SpaceGremlinListSelect`)  
  Selects targeted elements from a list using indices or ranges.
* **`List Count (SpaceGremlin)`** (`SpaceGremlinListCount`)  
  Returns the exact item count of a list.
* **`Simple Batch Index Overlay (SpaceGremlin)`** (`SimpleBatchIndexOverlay`)  
  Overlays visual index tags on images within a batch/list.
* **`Dynamic Batch Index Extractor (SpaceGremlin)`** (`DynamicBatchIndexExtractor`)  
  Extracts specific items dynamically based on batch positions.

---

### 🔤 Text, Timeline & Logic Helpers
* **`Enum Text Selector (SpaceGremlin)`** (`EnumTextSelector`)  
  Provides fixed drop-down enumeration options for text output.
* **`Dynamic Text Concat (SpaceGremlin)`** (`DynamicTextConcat`)  
  Dynamically concatenates multiple text strings.
* **`Shot Timeline Generator (SpaceGremlin)`** (`ShotTimelineGenerator`)  
  Generates timecodes and duration tags for video/shot timelines.
* **`Dual Prompt FL2VA / REF2VA (SpaceGremlin)`** (`SpaceGremlinDualPrompt`)  
  Two clearly labelled text areas, one prompt per mode. The `is_first_last` input (from Ref + First Last Optimizer) picks the one to output.
* **`Switch (SpaceGremlin)`** (`SpaceGremlinSwitch`)  
  Two inputs of any type and a boolean. Only the chosen side is computed, so one workflow can hold several modes. An unconnected side outputs nothing.
* **`Free VRAM (SpaceGremlin)`** (`SpaceGremlinFreeVRAM`)  
  Passes any type through and clears the graphics memory on the way. Place it right before a step that needs a lot of VRAM, such as a VAE decode or an upscale. `free_ram_after_run` also empties the RAM (models and cached results) once the run is finished.
* **`Bool OR (SpaceGremlin)`** (`SpaceGremlinBoolOR`) / **`Bool AND`** (`SpaceGremlinBoolAND`) / **`Bool XOR`** (`SpaceGremlinBoolXOR`)  
  Standard boolean logic gate nodes.
* **`Int Compare (SpaceGremlin)`** (`SpaceGremlinIntCompare`)  
  Integer comparison node (`==`, `>`, `<`, etc.) returning boolean flags.

---

## 📦 Installation

1. Open a terminal in your ComfyUI custom nodes directory:
   ```bash
   cd ComfyUI/custom_nodes/
   ```

2. Clone this repository:
   ```bash
   git clone https://github.com/SpaceGremlinAI/ComfyUI-SpaceGremlin-Toolkit.git
   ```

3. Restart ComfyUI and reload the page with `Ctrl + F5`.

No extra Python package is needed. Background removal in the image optimizers requires [ComfyUI-RMBG](https://github.com/1038lab/ComfyUI-RMBG).

---

## 📄 License

MIT License. Free to use and modify.
