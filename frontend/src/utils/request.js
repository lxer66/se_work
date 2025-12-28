// request.js
// 前端统一请求工具，基于 axios 封装。
// 主要功能：
// - 统一设置 baseURL，支持 Vite 代理
// - 请求/响应拦截器，统一处理错误与消息提示
// - 便于全局调用后端接口，减少重复代码

import router from '../router'
import axios from 'axios';
import { ElMessage } from 'element-plus';

// 创建 axios 实例，设置基础路径和超时时间
const request = axios.create({
    baseURL: '/api', // 统一走 Vite 代理，支持客户机访问
    timeout: 5000 // 设置超时时间为 5 秒
});

// 请求拦截器：请求发送前可统一处理（如添加 token、header 等）
request.interceptors.request.use(
    config => {
        // 在这里可以添加一些请求前的逻辑，比如设置请求头等
        // 例如，如果你的 API 需要一个 API 密钥或者其他的认证头部
        // config.headers['Authorization'] = `Bearer ${yourToken}`;
        return config;
    },
    error => {
        // 请求错误处理
        ElMessage.error('请求错误: ' + error.message);
        return Promise.reject(error);
    }
);

// 响应拦截器：统一处理后端响应和错误，弹窗提示友好信息
request.interceptors.response.use(
    response => {
        // 处理响应数据
        return response.data;
    },
    error => {
        // 响应错误处理
        if (error.response) {
            // 服务器返回了错误信息
            ElMessage.error(error.response.data.detail || '后端接口错误');
        } else if (error.request) {
            // 请求已经发送，但没有收到响应
            ElMessage.error('后端接口无响应');
        } else {
            // 在设置请求时发生了一些事情触发了错误
            ElMessage.error('请求错误: ' + error.message);
        }
        return Promise.reject(error);
    }
);

// 导出统一的 request 实例，供全局调用
export default request;
