# EmbroideryCleaner

A Python utility to clean and optimize embroidery files (specifically PES format) for Brother and other compatible machines. It handles jump stitches, lone stitches, color corrections via CSV, and ensures proper STOP/TRIM command sequences.

## Features

- **Jump Stitch to Trim Conversion**: Automatically converts long jump stitches (configurable threshold) into a sequence of STOP and TRIM commands to ensure cleaner machine stitching.
- **Lone Stitch Removal**: Removes isolated stitches that can cause thread nesting or machine issues.
- **Color Synchronization**: Syncs embroidery thread colors with a provided CSV file, ensuring the output PES and SVG files have accurate color representations.
- **STOP/TRIM Normalization**: Ensures every STOP command is followed by a TRIM and every TRIM is preceded by a STOP, improving machine compatibility.
- **SVG Preview**: Generates SVG previews of the modified embroidery patterns.
- **Thread Guide Generation**: Produces a text-based thread guide for the modified design.

## Requirements

- Python 3.x
- `pyembroidery` library

To install dependencies:
```bash
pip install pyembroidery
```

## Project Structure

- `main.py`: The main entry point that processes all PES files in the `Examples` directory.
- `embroidery_lib.py`: Core logic for embroidery manipulation using the `pyembroidery` library.
- `Examples/`: Directory containing source `.pes` and `.csv` files for testing.
- `Examples/outputs/`: Directory where processed files (`.pes`, `.svg`, `.txt`) are saved.

## Usage

1. Place your `.pes` files in the `Examples` directory.
2. (Optional) Place a `.csv` file with the same name as the PES file (e.g., `design.pes` and `design.csv`) to provide color information. The CSV should have columns for "thread number", "color" (hex), and "color name".
3. Run the cleaner:
```bash
python main.py
```
4. The cleaned files will be available in `Examples/outputs/`.

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.
