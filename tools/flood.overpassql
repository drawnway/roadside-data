[out:json][timeout:240];
(
  way["highway"]["flood_prone"="yes"];
  way["highway"]["hazard"~"flood"];
);
out tags geom;
