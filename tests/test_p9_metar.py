import unittest

import numpy as np
import pandas as pd

from config import CEILING_UNLIMITED_FT, FEATURES_ALLOWED, METAR_CONTINUOUS, METAR_DERIVED
from src.preprocessing import join_metar, prepare_metar

LAYERS = [f"skyc{i}" for i in range(1, 5)] + [f"skyl{i}" for i in range(1, 5)]


def _iem(rows):
    """rows: dicts con station, time y los campos que importen; el resto, NA."""
    frame = pd.DataFrame(rows)
    for col in ["gust", "wxcodes", *METAR_CONTINUOUS, *LAYERS]:
        if col not in frame.columns:
            frame[col] = np.nan
    frame["time"] = pd.to_datetime(frame["time"], utc=True)
    return frame


def _obs(station, time, **fields):
    base = {"station": station, "time": time, "tmpf": 70.0, "sknt": 8.0, "vsby": 10.0,
            "skyc1": "CLR"}
    base.update(fields)
    return base


def _flights(rows):
    frame = pd.DataFrame(rows, columns=["Origin", "Dest", "T_corte_utc"])
    frame["T_corte_utc"] = pd.to_datetime(frame["T_corte_utc"], utc=True)
    return frame


class PrepareMetarTests(unittest.TestCase):
    def _one(self, **fields):
        return prepare_metar(_iem([_obs("ATL", "2024-07-01T10:52Z", **fields)])).iloc[0]

    def test_ceiling_is_lowest_broken_or_overcast_layer(self):
        row = self._one(skyc1="FEW", skyl1=2000, skyc2="BKN", skyl2=5000, skyc3="OVC", skyl3=9000)
        self.assertEqual(row["ceiling_ft"], 5000)
        self.assertEqual(row["sky_cover"], 4)

    def test_clear_sky_is_unlimited_ceiling(self):
        row = self._one(skyc1="CLR")
        self.assertEqual(row["ceiling_ft"], CEILING_UNLIMITED_FT)
        self.assertEqual(row["sky_cover"], 0)

    def test_vertical_visibility_with_trailing_space_counts_as_ceiling(self):
        row = self._one(skyc1="VV ", skyl1=300)
        self.assertEqual(row["ceiling_ft"], 300)
        self.assertEqual(row["sky_cover"], 5)

    def test_absurd_heights_and_visibility_are_capped(self):
        row = self._one(skyc1="OVC", skyl1=235000, vsby=110.0)
        self.assertEqual(row["ceiling_ft"], CEILING_UNLIMITED_FT)
        self.assertEqual(row["vsby"], 10.0)

    def test_no_sky_report_is_missing_not_unlimited(self):
        row = self._one(skyc1=np.nan)
        self.assertTrue(np.isnan(row["ceiling_ft"]))
        self.assertTrue(np.isnan(row["sky_cover"]))

    def test_missing_gust_means_no_gust(self):
        self.assertEqual(self._one(sknt=12.0)["gust"], 12.0)
        self.assertEqual(self._one(sknt=12.0, gust=25.0)["gust"], 25.0)

    def test_duplicate_minute_keeps_the_most_complete_report(self):
        # A06/H19: IEM repite el minuto con una copia AUTO de MADIS sin tmpf ni wxcodes.
        full = _obs("ATL", "2025-06-14T23:40Z", wxcodes="TS", dwpf=70.0)
        partial = _obs("ATL", "2025-06-14T23:40Z", tmpf=np.nan, vsby=7.0)
        for rows in ([full, partial], [partial, full]):
            out = prepare_metar(_iem(rows))
            self.assertEqual(len(out), 1)
            self.assertEqual(out.attrs["metar_duplicates_dropped"], 1)
            row = out.iloc[0]
            self.assertEqual((row["tmpf"], row["vsby"], row["wx_thunder"]), (70.0, 10.0, 1))

    def test_reports_in_other_minutes_or_stations_are_kept(self):
        out = prepare_metar(_iem([
            _obs("ATL", "2025-06-14T23:40Z"),
            _obs("ATL", "2025-06-14T23:52Z"),
            _obs("BOS", "2025-06-14T23:40Z"),
        ]))
        self.assertEqual(len(out), 3)
        self.assertEqual(out.attrs["metar_duplicates_dropped"], 0)

    def test_weather_codes_become_flags(self):
        row = self._one(wxcodes="-TSRA BR")
        self.assertEqual((row["wx_thunder"], row["wx_rain"], row["wx_obscuration"]), (1, 1, 1))
        self.assertEqual((row["wx_snow"], row["wx_freezing"]), (0, 0))
        quiet = self._one()
        self.assertEqual(quiet[["wx_thunder", "wx_rain", "wx_snow"]].tolist(), [0, 0, 0])
        self.assertEqual(self._one(wxcodes="-FZRA")["wx_freezing"], 1)

    def test_squall_and_funnel_cloud_are_severe(self):
        """D20: SQ (turbonada) y FC (tromba o nube embudo) activan wx_severe."""
        self.assertEqual(self._one(wxcodes="+TSRA SQ")["wx_severe"], 1)
        self.assertEqual(self._one(wxcodes="+FC")["wx_severe"], 1)
        self.assertEqual(self._one(wxcodes="-TSRA BR")["wx_severe"], 0)
        self.assertEqual(self._one()["wx_severe"], 0)

    def test_has_ceiling_separates_no_ceiling_from_a_height(self):
        """D20: 1 con capa BKN/OVC/VV; 0 con cielo despejado o solo FEW/SCT; NA sin informe de cielo."""
        self.assertEqual(self._one(skyc1="FEW", skyl1=2000, skyc2="OVC", skyl2=5000)["has_ceiling"], 1)
        self.assertEqual(self._one(skyc1="VV ", skyl1=300)["has_ceiling"], 1)
        clear = self._one()
        self.assertEqual((clear["has_ceiling"], clear["ceiling_ft"]), (0, CEILING_UNLIMITED_FT))
        self.assertEqual(self._one(skyc1="SCT", skyl1=4000)["has_ceiling"], 0)
        self.assertTrue(np.isnan(self._one(skyc1=np.nan)["has_ceiling"]))

    def test_gust_excess_is_the_gust_above_the_sustained_wind(self):
        """D20: sin racha informada vale 0 (gust se rellena con sknt); con racha, la diferencia."""
        self.assertEqual(self._one(sknt=12.0)["gust_excess"], 0.0)
        self.assertEqual(self._one(sknt=12.0, gust=25.0)["gust_excess"], 13.0)
        self.assertTrue(np.isnan(self._one(sknt=np.nan)["gust_excess"]))


    def test_gust_below_sustained_wind_voids_sknt(self):
        """D27/H23: LAS 23-ago-2024, COR 180116G25KT. La racha informada se conserva."""
        row = self._one(sknt=116.0, gust=25.0)
        self.assertTrue(np.isnan(row["sknt"]))
        self.assertEqual(row["gust"], 25.0)
        self.assertTrue(np.isnan(row["gust_excess"]))

    def test_extreme_wind_without_phenomenon_voids_sknt_and_gust(self):
        """D27/H23: MCO 21-oct-2024, 30669KT sin racha ni fenómeno."""
        row = self._one(sknt=69.0)
        self.assertTrue(all(np.isnan(row[c]) for c in ("sknt", "gust", "gust_excess")))

    def test_extreme_wind_with_phenomenon_or_at_the_limit_is_kept(self):
        self.assertEqual(self._one(sknt=69.0, wxcodes="+TSRA SQ")["sknt"], 69.0)
        self.assertEqual(self._one(sknt=60.0)["sknt"], 60.0)
        self.assertEqual(self._one(sknt=20.0, gust=20.0)["sknt"], 20.0)

    def test_impossible_wind_is_counted_and_marked_missing_in_the_join(self):
        metar = prepare_metar(_iem([_obs("ATL", "2024-07-01T10:52Z", sknt=116.0, gust=25.0),
                                    _obs("BOS", "2024-07-01T10:52Z")]))
        self.assertEqual(metar.attrs["metar_transformations"]["sknt_implausible"], 1)
        out = join_metar(_flights([("ATL", "BOS", "2024-07-01T12:00Z")]), metar)
        self.assertEqual(out["sknt_metar_origin_was_missing"].iloc[0], 1)
        self.assertEqual(out["sknt_metar_dest_was_missing"].iloc[0], 0)

class JoinMetarTests(unittest.TestCase):
    def setUp(self):
        self.metar = prepare_metar(_iem([
            _obs("ATL", "2024-07-01T06:52Z", tmpf=60.0),
            _obs("ATL", "2024-07-01T07:52Z", tmpf=61.0),
            _obs("ATL", "2024-07-01T08:00Z", tmpf=99.0),   # justo en el corte: no vale
            _obs("ATL", "2024-07-01T08:52Z", tmpf=99.0),   # despues del corte
            _obs("DFW", "2024-07-01T07:30Z", tmpf=80.0, vsby=np.nan),
            _obs("DFW", "2024-07-01T12:52Z", tmpf=99.0),   # hora de llegada: no vale
        ]))

    def test_last_report_strictly_before_the_cutoff_on_both_sides(self):
        flights = _flights([("ATL", "DFW", "2024-07-01T08:00Z")])
        row = join_metar(flights, self.metar).loc[0]
        self.assertEqual(row["tmpf_metar_origin"], 61.0)
        self.assertEqual(row["metar_age_min_origin"], 8.0)
        self.assertEqual(row["tmpf_metar_dest"], 80.0)
        self.assertEqual(row["metar_age_min_dest"], 30.0)

    def test_missing_value_is_flagged(self):
        row = join_metar(_flights([("ATL", "DFW", "2024-07-01T08:00Z")]), self.metar).loc[0]
        self.assertTrue(np.isnan(row["vsby_metar_dest"]))
        self.assertEqual(row["vsby_metar_dest_was_missing"], 1)
        self.assertEqual(row["vsby_metar_origin_was_missing"], 0)

    def test_outside_tolerance_or_without_station_is_empty_and_flagged(self):
        flights = _flights([
            ("ATL", "BNA", "2024-07-01T12:00Z"),   # ultimo ATL 08:52, 3 h 8 min antes: vale
            ("ATL", "BNA", "2024-07-01T13:00Z"),   # 4 h 8 min: fuera de la tolerancia
        ])
        result = join_metar(flights, self.metar)
        self.assertEqual(result.loc[0, "tmpf_metar_origin"], 99.0)
        self.assertTrue(np.isnan(result.loc[1, "tmpf_metar_origin"]))
        self.assertEqual(result.loc[1, "tmpf_metar_origin_was_missing"], 1)
        self.assertTrue(np.isnan(result.loc[1, "metar_age_min_origin"]))
        self.assertTrue(result["tmpf_metar_dest"].isna().all())
        self.assertEqual(result.attrs["metar_coverage"], {"origin": 1, "dest": 0})

    def test_rows_and_order_are_kept_even_without_cutoff(self):
        flights = _flights([
            ("DFW", "ATL", "2024-07-01T08:00Z"),
            ("ATL", "DFW", None),
            ("ATL", "DFW", "2024-07-01T08:00Z"),
        ])
        result = join_metar(flights, self.metar)
        self.assertEqual(len(result), 3)
        self.assertEqual(result["Origin"].tolist(), ["DFW", "ATL", "ATL"])
        self.assertEqual(result.loc[0, "tmpf_metar_origin"], 80.0)
        self.assertTrue(np.isnan(result.loc[1, "tmpf_metar_origin"]))
        self.assertEqual(result.loc[2, "tmpf_metar_origin"], 61.0)

    def test_nothing_after_the_cutoff_changes_the_features(self):
        """Hecho cuando de P9: alterar reportes posteriores al corte no cambia nada."""
        flights = _flights([("ATL", "DFW", "2024-07-01T08:00Z"), ("DFW", "ATL", "2024-07-01T08:00Z")])
        base = join_metar(flights, self.metar)
        altered = self.metar.copy()
        later = altered["metar_time"] >= pd.Timestamp("2024-07-01T08:00Z")
        altered.loc[later, ["tmpf", "vsby", "ceiling_ft", "wx_thunder"]] = [-50.0, 0.0, 100.0, 1]
        pd.testing.assert_frame_equal(base, join_metar(flights, altered))

    def test_every_new_column_is_in_the_allowlist(self):
        flights = _flights([("ATL", "DFW", "2024-07-01T08:00Z")])
        new = set(join_metar(flights, self.metar).columns) - set(flights.columns)
        self.assertEqual(new - FEATURES_ALLOWED, set())
        self.assertEqual(len(new), 2 * (2 * len(METAR_CONTINUOUS) + len(METAR_DERIVED) + 1))
        for name in ("has_ceiling", "gust_excess", "wx_severe"):          # D20
            self.assertIn(f"{name}_metar_origin", new)


if __name__ == "__main__":
    unittest.main()
