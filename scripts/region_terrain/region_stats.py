import rasterio, numpy as np, json
D="data/raw/region_terrain/"
def r(n):
    with rasterio.open(D+n+".tif") as s: return s.read(1).astype("float32")
z=r("elev_90m"); s=r("slope_90m"); asp=r("aspect_90m"); fo=r("frac_forest_90m"); si=r("frac_snowice_90m"); ba=r("frac_bare_90m")
sr=r("sun_ratio_dec21_90m"); srm=r("sun_ratio_mar21_90m"); sx=r("sx_300m_SW_90m"); sxw=r("sx_300m_W_90m"); tpi=r("tpi_500m_90m")
ok=~np.isnan(z)&~np.isnan(fo)
n=ok.sum(); P=lambda m: round(100*float((m&ok).sum())/n,1)
out={}
out["cells"]=int(n); out["area_km2"]=round(n*0.0081)
out["elev_bands_pct"]={"below 1700":P(z<1700),"1700-1950":P((z>=1700)&(z<1950)),"1950-2350 (plots)":P((z>=1950)&(z<2350)),"2350-2700":P((z>=2350)&(z<2700)),"above 2700":P(z>=2700)}
out["slope_pct"]={"<15":P(s<15),"15-30":P((s>=15)&(s<30)),"30-45 (avalanche start zones)":P((s>=30)&(s<45)),">=45":P(s>=45)}
out["cover_pct"]={"mostly forest":P(fo>=0.5),"mostly open/rock":P((fo<0.5)&(si<0.5)),"glacier/snow":P(si>=0.5)}
like=(z>=1950)&(z<2350)&(s<15)&(fo>=0.5)
out["like_plots_pct"]=P(like)
like2=(z>=1850)&(z<2450)&(s<20)
out["like_plots_loose_pct (elev 1850-2450, slope<20, any cover)"]=P(like2)
av=(s>=30)&(s<45)&(z>=1700)
out["avalanche_terrain_by_band_pct"]={"1700-2100":P(av&(z<2100)),"2100-2500":P(av&(z>=2100)&(z<2500)),"above 2500":P(av&(z>=2500))}
out["dec_sun_ratio_pct"]={"under 0.3 (dark north slopes)":P(sr<0.3),"0.3-0.8":P((sr>=0.3)&(sr<0.8)),"0.8-1.3 (like flat)":P((sr>=0.8)&(sr<1.3)),"over 1.3":P(sr>=1.3)}
av_ok=av&ok
out["dec_sun_ratio_in_avalanche_terrain_pct"]={"under 0.3":round(100*float((av_ok&(sr<0.3)).sum())/av_ok.sum(),1),"over 1.3":round(100*float((av_ok&(sr>=1.3)).sum())/av_ok.sum(),1)}
out["dec_sun_ratio_range_plots"]=[0.35,1.56]
out["sun_ratio_mar21_pct_over_1.5"]=P(srm>=1.5)
out["sx300_SW"]={"exposed (<-5)":P(sx<-5),"sheltered (>5)":P(sx>5)}
print(json.dumps(out,indent=1))
json.dump(out,open("data/raw/region_terrain/region_vs_plots.json","w"),indent=1)
np.save("data/raw/region_terrain/like_plots_90m.npy",like)
