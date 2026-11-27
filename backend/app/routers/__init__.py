"""业务路由汇总：所有模块共用一套资源路由，流水线路由独立注册。"""
from __future__ import annotations

from app.routers import resource, pipeline_routes, wok_routes

# wok_routes 使用固定前缀 /api/wok，必须排在动态 /api/{module} 资源路由之前
ROUTERS = [wok_routes, resource, pipeline_routes]