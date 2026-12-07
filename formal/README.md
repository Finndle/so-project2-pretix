# 配额临界区的轻量形式化验证

## 目的

用一个很小的抽象模型检查“读配额—加锁—复查—扣减”这一临界区是否可能超卖。它不是对 pretix 全部代码的证明，而是对锁协议本身的穷举检查。

## 模型

- 配额 `QUOTA = 3`；
- 两个并发客户端；
- 状态：`(remaining, orders, lock_held, pending_reads)`；
- 操作：读配额、获取锁、复查并提交、释放锁；
- 不变式：

```text
remaining >= 0
orders <= QUOTA
remaining + orders == QUOTA
```

## 运行

```powershell
python formal/quota_lock.py
```

结果写入 `formal/result.json`。

## 当前结果

```text
safe_with_lock:  invariant_holds = true,  states = 16
unsafe_without_lock: invariant_holds = false, states = 11
counterexample: remaining = 2, orders = 2
pass: true
```

解释：

- 有锁时，所有交错都满足不变式；
- 无锁时，两个客户端可以读到同一个旧配额，随后各自提交，出现`remaining + orders > QUOTA`，即配额守恒被破坏；
- 这个反例的状态是`remaining=2, orders=2, QUOTA=3`，此时`orders=2`尚未超过`QUOTA=3`，所以它不是“已经卖出4张”的瞬时超卖，而是账目已经不再守恒；如果继续接受请求，就会导致超卖；
- 因此这里表述为“配额守恒被破坏的反例”，不把它夸大成已经观测到`orders > QUOTA`。

## 边界

这是有界状态空间上的模型检查，不是TLA+证明，也不是对pretix源码的验证。模型只保留配额扣减和互斥锁，省略了订单、支付、数据库事务等细节；因此结论应表述为“简化锁协议通过了穷举检查”，不能写成“整个pretix已经形式化验证”。
