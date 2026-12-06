import rasterio, numpy as np, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, ListedColormap
from rasterio.warp import transform
D="data/raw/region_terrain/"
def r(n):
    with rasterio.open(D+n+".tif") as s: return s.read(1).astype("float32"), s.transform
z,tr=r("elev_90m"); sr,_=r("sun_ratio_dec21_90m"); fo,_=r("frac_forest_90m"); si,_=r("frac_snowice_90m")
like=np.load("data/raw/region_terrain/like_plots_90m.npy")
dzdy,dzdx=np.gradient(z,90); az,alt=np.radians(315),np.radians(40)
sl=np.arctan(np.hypot(dzdx,dzdy)); aspct=np.arctan2(-dzdx,dzdy)
hs=np.sin(alt)*np.cos(sl)+np.cos(alt)*np.sin(sl)*np.cos(az-aspct); hs=np.clip(hs,0,1)
ext=[tr.c, tr.c+tr.a*z.shape[1], tr.f+tr.e*z.shape[0], tr.f]
P={"Bow Summit":(-116.47950,51.70946),"Goat's Eye":(-115.75462,51.08953),"Simpson":(-115.98430,50.98516),"Parker Ridge":(-117.10408,52.19587)}
pts={k:transform("EPSG:4326","EPSG:32611",[v[0]],[v[1]]) for k,v in P.items()}
fig,ax=plt.subplots(1,3,figsize=(16,8.2),dpi=110)
ink="#2b2b2b"
def plots(a):
    for k,(x,y) in pts.items():
        a.plot(x[0],y[0],"o",ms=8,mfc="#ffffff",mec=ink,mew=2,zorder=5)
        a.annotate(k,(x[0],y[0]),xytext=(7,4),textcoords="offset points",fontsize=9,color=ink,zorder=6,
                   bbox=dict(boxstyle="round,pad=0.2",fc="white",ec="none",alpha=0.8))
    a.set_xticks([]); a.set_yticks([])
    for s in a.spines.values(): s.set_visible(False)
ax[0].imshow(hs,cmap="gray",extent=ext,vmin=-0.1,vmax=1.1)
m=np.ma.masked_where(~like,like.astype(float))
ax[0].imshow(m,cmap=ListedColormap(["#1f6fd1"]),extent=ext,alpha=0.9)
ax[0].set_title("Terrain like the study plots (blue): 4% of the area\n1950-2350 m, gentle ground, in or beside forest",fontsize=10,color=ink,loc="left")
plots(ax[0])
div=LinearSegmentedColormap.from_list("d",["#2b5fa8","#9fb9de","#e6e6e6","#f0b27a","#c2571a"])
im=ax[1].imshow(np.log2(np.clip(sr,0.05,4)),cmap=div,vmin=-3,vmax=3,extent=ext)
ax[1].imshow(hs,cmap="gray",extent=ext,alpha=0.25)
cb=fig.colorbar(im,ax=ax[1],orientation="horizontal",fraction=0.04,pad=0.02,ticks=[-3,-2,-1,0,1,2,3])
cb.ax.set_xticklabels(["1/8","1/4","1/2","same","2x","4x","8x"],fontsize=8); cb.outline.set_visible(False)
cb.set_label("clear-sky direct sun on 21 Dec, compared with flat open ground",fontsize=8,color=ink)
ax[1].set_title("Winter sun: north slopes get almost none,\nsouth slopes several times flat ground",fontsize=10,color=ink,loc="left"); plots(ax[1])
cov=np.full(z.shape,np.nan); cov[fo>=0.5]=0; cov[(fo<0.5)]=1; cov[si>=0.5]=2
ax[2].imshow(hs,cmap="gray",extent=ext,vmin=-0.1,vmax=1.1)
ax[2].imshow(cov,cmap=ListedColormap(["#3f7f4f","#c9b48a","#8fd3ec"]),extent=ext,alpha=0.6,vmin=0,vmax=2)
from matplotlib.patches import Patch
ax[2].legend(handles=[Patch(fc="#3f7f4f",alpha=.6,label="mostly forest (56%)"),Patch(fc="#c9b48a",alpha=.6,label="open, alpine or rock (40%)"),Patch(fc="#8fd3ec",alpha=.6,label="glacier or permanent snow (4%)")],loc="lower left",fontsize=8,frameon=True)
ax[2].set_title("Ground cover (ESA WorldCover 2021)",fontsize=10,color=ink,loc="left"); plots(ax[2])
fig.suptitle("Banff, Yoho, Kootenay and Parker Ridge: about 25,000 km² at 90 m",fontsize=12,color=ink,x=0.01,y=1.03,ha="left")
plt.tight_layout(); plt.savefig("data/raw/region_terrain/region-terrain-maps.png",bbox_inches="tight")
