'use strict';
const A=require('../archive.cjs');
// Freeze the agent before constructing the second device. Freeze the test code
// and all dependencies separately before looking at either test population.
const deps=['agency.js','credit.js','student.js','check_inquiry.js','scientist.js','retention.js','transfer.js','plastic.js','../neuro/circuit.js','archive.cjs','contingency/agent.cjs','contingency/bench.cjs','contingency/lock.cjs'];
const design={
  label:'自主探索 01 | 电脑独立副本，无语言模型，无外部奖励。不是板上 B。',
  controls:'只预置 3 个位置可变的端口、两拍各 4 种动作（含等待）、8 个二值传感器、局部预测学习、内驱和两条件目标语法。行动前固定计划，不提供物体答案、目标或奖金。自动装置在均匀动作下输出分布相同。',
  population:'800001..800016 为调试；801001..801016 仅检查管道。两批正式个体使用独立种子，不因目标个数或结果删减。每个种子只计一票。',
  n:128,first:[811001,821001],duration:512,tail:128,
  sequence:'同一状态从空白出发，512次后对调可控与自动接线，再512次；换成新装置但保留原记忆，再各512次。测试装置只在冻结策略之后实现，非外部双盲。不将重新学习说成零样本迁移。',
  evaluations:'每段最后128次的自由选择、各端口的行动预测；每段末由外部评估器穷举16组干预，真值不回写。不同历史的副本进入同一现状，比较前32次选择。匹配回放：固定已经发生的观测，先验证原行动的观测等价，再更改行动检查实际影响，另用保持感知频数的干扰。',
  goal:'所有首次登记的未见双条件模式，无论成败均记录。比较实际首步、同一时刻同一端口均匀动作期望以及反转一个目标位后的动作。另查三次尝试内达成、主动放弃、目标屏蔽、替代手段及解除目标。未提出记个体差值为零，报告覆盖率。',
  gates:'预设实际差值与区间为本实验的操作标准，不等同意志、理解或开放目标。每批独立报告，以个体配对差的平均值 ±1.96 标准误作描述区间。分设备和换线前后单报，不以平均掩盖失败。',
  conditions:{
    effect:'对全部动作的预测平方误差相对只读总体频率的改善下界 >0.04，自动端伪效应均方根均值 <0.25；在只需两步组合的感知位上，联合记忆相对仅分解预测的改善下界 >0.02。',
    choice:'换线前后，真实端自由访问比例相比屏蔽预测收益的差下界均 >0.10；同一环境不同历史的旧偏好差下界 >0.05。',
    goal:'每种装置各自首次出现后512次：至少半数种子提出实际可控端的未见组合；首步达成率对均匀动作、对屏蔽目标的配对差下界均 >0.10。另列自动端结果，若不能排除过度尝试则不宣称会拒绝无效目标。',
    transfer:'冻结同一控制器。只有两批的两种设备在相应条件全部达标，才支持受限跨装置复用。另报冷启动与带旧经历的差，不等价于正迁移。'
  }
};
const frozen=()=>({...design,pins:Object.fromEntries(deps.map(f=>[f,A.digest(f)]))});
if(require.main===module)console.log('controller lock',A.retain('contingency/controller_lock.json',frozen()));
module.exports=frozen;
