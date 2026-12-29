-- 导入校验。跨区要素在各区独立裁剪，源对象按类型和编号去重。
WITH features AS (
    SELECT 'road' AS layer,district,osm_type,osm_id,geom FROM hangzhou_osm.road
    UNION ALL SELECT 'water',district,osm_type,osm_id,geom FROM hangzhou_osm.water
    UNION ALL SELECT 'waterway',district,osm_type,osm_id,geom FROM hangzhou_osm.waterway
    UNION ALL SELECT 'poi',district,osm_type,osm_id,geom FROM hangzhou_osm.poi
    UNION ALL SELECT 'boundary',district,osm_type,osm_id,geom FROM hangzhou_osm.boundary
)
SELECT layer,count(*) AS rows,count(DISTINCT(osm_type,osm_id)) AS sources,
 count(*) FILTER(WHERE district='拱墅区') AS gongshu,count(*) FILTER(WHERE district='上城区') AS shangcheng,
 count(*) FILTER(WHERE district='西湖区') AS xihu,count(*) FILTER(WHERE district='滨江区') AS binjiang,
 count(*) FILTER(WHERE NOT ST_IsValid(geom) OR ST_IsEmpty(geom) OR ST_SRID(geom)<>4549) AS invalid
FROM features GROUP BY layer ORDER BY layer;
SELECT district, round((ST_Area(geom)/1000000)::numeric,2) AS km2 FROM hangzhou_osm.boundary;
SELECT count(*) AS spatial_indexes FROM pg_indexes WHERE schemaname='hangzhou_osm' AND indexdef ILIKE '%using gist%';
SELECT district,category,count(*) FROM hangzhou_osm.poi
WHERE category IN ('hospital','pharmacy','clinic','marketplace','park','supermarket')
GROUP BY district,category ORDER BY district,category;
