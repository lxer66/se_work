<!--
Login.vue
登录页面，包含账号密码表单、角色判断、登录跳转逻辑。
-->
<script setup>
// 登录页面脚本
// - 校验用户名密码
// - 匹配不同角色（用户/管理员/前台/经理）
// - 登录成功后跳转对应页面
<style scoped>
/* 登录页面样式，居中美观 */
<template>
    <div>
        <div class="login-container">
            <div style="width:350px" class="login-box">
                <div style="font-weight: bold; font-size: 24px; text-align: center; margin-bottom: 30px;">登 录</div>
                <el-form :model="data.form" ref="formRef" :rules="rules">
                    <el-form-item prop="username">
                        <el-input prefix-icon="User" v-model="data.form.username" placeholder="请输入账号"/>
                    </el-form-item>
                    <el-form-item prop="password">
                        <el-input show-password prefix-icon="Lock" v-model="data.form.password" placeholder="请输入密码"/>
                    </el-form-item>
                    <el-button type="primary" style="width: 100%" @click="login">登录</el-button>
                </el-form>
                <div style="margin-top: 30px; text-align: right;">
                    还没有账号？<a href="/register">请注册</a>
                </div>
            </div>
        </div>
    </div>
</template>

<script setup>
import { reactive, ref } from "vue";
import request from "@/utils/request";
import { ElMessage } from "element-plus";

const data = reactive({
    form: {
        username: '',
        password: ''
    }
});

const rules = reactive({
    username: [
        { required: true, message: '请输入账号', trigger: 'blur' },
    ],
    password: [
        { required: true, message: '请输入密码', trigger: 'blur' },
    ],
});

const formRef = ref();

const login = () => {
    formRef.value.validate((valid) => {
        if (valid) {
            // 定义五个的用户
            const users = [
                { username: 'u1', password: '1' },
                { username: 'u2', password: '2' },
                { username: 'u3', password: '3' },
                { username: 'u4', password: '4' },
                { username: 'u5', password: '5' }
            ];

            const inputUsername = data.form.username;
            const inputPassword = data.form.password;

            const user = users.find(u => u.username === inputUsername && u.password === inputPassword);
            
            let role;
            if (data.form.username === 'monitor' && data.form.password === '6') {
                role = '空调管理员';
            } else if (data.form.username === 'reception' && data.form.password === '6'){
                role = '前台服务员';
            } else if (data.form.username === 'manager' && data.form.password === '6'){
                role = '酒店经理';
            } else if(user){
                role = '用户';
            } else{
                ElMessage.error('用户账号或密码错误')
            }
            
            if (role === '用户') {
                request.get(`/login/${user.username}`).then(res => {
                    if (res && (res.status === 'OK' || typeof res === 'string')) {
                        ElMessage.success('登录成功');
                        localStorage.setItem('user', JSON.stringify({ username: user.username }));  
                        localStorage.setItem('user-role', role); 
                        location.href = '/manager/home';
                    } else {
                        ElMessage.error('登录失败: ' + (res.message || '未知错误'));
                    }
                }).catch(error => {
                    ElMessage.error('请求失败: ' + error.message);
                });
            }

            if (role==='空调管理员'||role==='前台服务员'||role==='酒店经理') {
                localStorage.setItem('user-role', role); 
                ElMessage.success(`${role}登录成功`);

                switch(role) {
                    case '空调管理员':
                        location.href = '/manager/admin';
                        break;
                    case '前台服务员':
                        location.href = '/manager/front_desk';
                        break;
                    case '酒店经理':
                        location.href = '/manager/hotel_manager';
                        break;
                }
            }   
        } else {
            ElMessage.error('表单验证失败');       
        }
    });
};

</script>

<style scoped>
.login-container{
    min-height: 100vh; 
    overflow: hidden; 
    display: flex; 
    align-items: center; 
    justify-content: center;
    background-image: url("@/assets/imgs/loginbg.png");
    background-size: cover;
}
.login-box{
    background-color: #fff;
    box-shadow: 0 0 10px rgba(0,0,0,0.1);
    border: 1px solid #ddd;
    padding: 30px;
    border-radius: 5px;
}
</style>