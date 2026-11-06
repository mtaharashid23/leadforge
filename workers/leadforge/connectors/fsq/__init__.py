"""Foursquare OS Places connector (spec §4.2): open POI dataset (Apache-2.0), queried locally with DuckDB.

The dataset is gated on Hugging Face (free account + accepting its terms). `scripts/fsq_extract.py`
downloads one country once into `data/fsq/<CC>.parquet`; searches then run fully offline.
"""
