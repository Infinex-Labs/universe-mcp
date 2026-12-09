# Observation gallery

[Back to Universe MCP](../README.md)

![NASA mission data rendered as three panels: Hurricane Milton, Tycho crater, and the solar corona.](assets/universe-observations.jpg)

These panels use real provider imagery, not generated illustrations. The Earth and Moon tiles were stitched, cropped, and resized; the solar browse frame was resized and displayed in false color. The composite is for illustration, not calibrated pixels, measurements, or scientific publication. No source raster or FITS product is bundled.

## 01 / Hurricane Milton

**Terra MODIS true-color corrected reflectance, October 8, 2024.** Four NASA GIBS geographic tiles show Milton over the Gulf of Mexico. The crop uses roughly 94–83°W and 18–27°N before framing. [NASA’s Terra MODIS account of the observation](https://modis.gsfc.nasa.gov/gallery/individual.php?db_date=2024-10-10) · [GIBS attribution guidance](https://nasa-gibs.github.io/gibs-api-docs/).

**Credit:** NASA Terra MODIS, NASA EOSDIS LANCE, and NASA GIBS. Try `get_gibs_tile(day="2024-10-08", zoom=5, row=7, col=9, sensor="terra", verify_bytes=True)` for one of the source tiles.

## 02 / Tycho crater

**Lunar Reconnaissance Orbiter Camera wide-angle mosaic.** Six NASA Moon Trek WMTS tiles show Tycho and its surroundings. The crop uses roughly 15–7°W and 47–39°S in lunar coordinates before framing. [NASA Moon Trek](https://trek.nasa.gov/moon/) · [NASA description of the LROC WAC mosaic](https://science.nasa.gov/photojournal/nearside-spectacular/).

**Credit:** NASA/GSFC/Arizona State University, via NASA/JPL Solar System Treks. Try `get_moon_trek_tile(zoom=5, row=23, col=29, verify_bytes=True)`.

## 03 / Solar corona

**SDO AIA 335 Å extreme ultraviolet, January 2, 2014, at 00:00:02.620 UTC.** The panel uses Helioviewer observation `32271665` and a display-only false-color palette. [Original browse JP2](https://api.helioviewer.org/v2/getJP2Image/?id=32271665) · [Exact verification record](sdo-browse-verification.md) · [SDO browse-use rules](https://sdo.gsfc.nasa.gov/data/rules.php).

**Credit:** Courtesy of NASA/SDO and the AIA, EVE, and HMI science teams. Try `get_sdo_observation(when="2014-01-01T23:59:59Z", channel="335", max_delta_seconds=8, verify_browse=True)`.

## Original tile references

### Terra MODIS true color

- [WMTS tile `5/7/9`](https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/2024-10-08/250m/5/7/9.jpeg) · SHA-256 `557049d298f0f8518bee1c08f9f2c47ce9e797df1206c0e9ee735681a83a250b`
- [WMTS tile `5/7/10`](https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/2024-10-08/250m/5/7/10.jpeg) · SHA-256 `e399847ec61dd4f233ed28aecc3d60cc01c9dbf3d74ec4398a265ddc15e5f41a`
- [WMTS tile `5/8/9`](https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/2024-10-08/250m/5/8/9.jpeg) · SHA-256 `f6f2e9ed8b44bbdfd0146b0461dd17e4d4a9ca2beaf893bcd3a715683c46909b`
- [WMTS tile `5/8/10`](https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/2024-10-08/250m/5/8/10.jpeg) · SHA-256 `7aa8fc6404e2b7587fa080bf9e0326549776bcc80365e0d16210c9ee8322562e`

### Moon Trek LRO WAC

- [WMTS tile `5/22/29`](https://trek.nasa.gov/tiles/Moon/EQ/LRO_WAC_Mosaic_Global_303ppd_v02/1.0.0/default/default028mm/5/22/29.jpg) · SHA-256 `7912b7f205a20ebe35cd27e718ae86e898a8c8b965cf6fc542a814447d2eac13`
- [WMTS tile `5/22/30`](https://trek.nasa.gov/tiles/Moon/EQ/LRO_WAC_Mosaic_Global_303ppd_v02/1.0.0/default/default028mm/5/22/30.jpg) · SHA-256 `15122a34549b4e0b09f64c5f6a34f8c9170e0fb3e6b8587658a8c00479be2820`
- [WMTS tile `5/23/29`](https://trek.nasa.gov/tiles/Moon/EQ/LRO_WAC_Mosaic_Global_303ppd_v02/1.0.0/default/default028mm/5/23/29.jpg) · SHA-256 `221d8bda24c87f25d4b8dfbe182b82b4b4d76ffe752b9dc9f297e21ad4655337`
- [WMTS tile `5/23/30`](https://trek.nasa.gov/tiles/Moon/EQ/LRO_WAC_Mosaic_Global_303ppd_v02/1.0.0/default/default028mm/5/23/30.jpg) · SHA-256 `d2676c2dd98f83af1483fffb077887c86e22d8faa6ee5cf36f46419ecfe5886a`
- [WMTS tile `5/24/29`](https://trek.nasa.gov/tiles/Moon/EQ/LRO_WAC_Mosaic_Global_303ppd_v02/1.0.0/default/default028mm/5/24/29.jpg) · SHA-256 `453a5896ff41f533341d101e0ced5e7b144d3127927e787adacc38eec7764070`
- [WMTS tile `5/24/30`](https://trek.nasa.gov/tiles/Moon/EQ/LRO_WAC_Mosaic_Global_303ppd_v02/1.0.0/default/default028mm/5/24/30.jpg) · SHA-256 `4ce7351e44a484dbc353c9599f9ef9d6fffaf88402801d47ea73ed86b836f265`

The repository’s MIT license applies to software, not underlying NASA products. Follow [NASA’s media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/) and applicable instrument or archive terms. No endorsement is implied.
