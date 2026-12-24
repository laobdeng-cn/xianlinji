export const helpCategories = [
  { id: 'shopping', title: '购物下单', hint: '下单 / 支付 / 取消', icon: 'cart', tone: 'green' },
  { id: 'delivery', title: '订单与物流', hint: '查询 / 发货 / 收货', icon: 'mine-orders', tone: 'orange' },
  { id: 'refund', title: '售后与退款', hint: '退货 / 退款 / 售后', icon: 'mine-refund', tone: 'red' },
  { id: 'merchant', title: '商家相关', hint: '入驻 / 资质 / 经营', icon: 'store', tone: 'blue' },
  { id: 'account', title: '账号与安全', hint: '登录 / 资料 / 设置', icon: 'user', tone: 'purple' },
  { id: 'payment', title: '支付与发票', hint: '微信支付 / 发票', icon: 'mine-wallet', tone: 'green' },
  { id: 'offers', title: '活动与优惠', hint: '优惠 / 活动规则', icon: 'cart-gift', tone: 'blue' },
  { id: 'other', title: '其他问题', hint: '意见反馈 / 使用建议', icon: 'mine-help', tone: 'green' },
] as const

export type HelpCategory = typeof helpCategories[number]['id']

interface HelpArticle {
  id: string
  category: HelpCategory
  title: string
  summary?: string
  steps: string[]
  hot?: boolean
}

export const helpArticles: HelpArticle[] = [
  { id: 'buy', category: 'shopping', title: '如何下单购买商品？', hot: true,
    summary: '您可以按照以下步骤在自戎贡耕小程序下单购买商品：',
    steps: [
      '浏览商品：在首页或分类中找到想购买的商品。',
      '选择商品：点击「加入菜篮子」或「立即购买」。',
      '提交订单：核对商品、数量、收货地址和配送方式。',
      '完成付款：微信支付开放时，按页面提示完成付款。',
      '查看配送：在「我的订单」查看发货和收货进度。',
    ],
  },
  { id: 'shipping', category: 'delivery', title: '订单多久会发货？可以查看物流吗？', hot: true, steps: [
    '商品支持的配送方式及可预约时段，以确认订单页显示为准。',
    '发货后可在「我的订单」打开订单详情，查看商家填写的配送信息。',
    '多家店铺的订单可以分开发货，请逐个查看店铺包裹的进度。',
  ] },
  { id: 'quality', category: 'refund', title: '收到商品有质量问题怎么办？', steps: [
    '请保留商品和包装，并拍照记录收到的情况。',
    '进入「我的订单」，在对应店铺订单的售后区域提交申请，说明商品和问题。',
    '如需补充照片或沟通处理方式，请联系在线客服。',
  ] },
  { id: 'refund', category: 'refund', title: '如何申请退款？退款多久能到账？', steps: [
    '在订单详情打开售后区域。按页面提供的选项选择整单退款或按商品和数量申请。',
    '在订单详情跟进审核和退款进度。退款结果及到账时间以微信支付和实际入账为准。',
  ] },
  { id: 'apply', category: 'merchant', title: '商家如何入驻平台？需要什么条件？', steps: [
    '自戎贡耕合作农场实行定向邀请入驻，请先联系平台运营专员获取 MCH-XXXXXX 定向入驻码。',
    '从「我的 → 商家工作台 → 受邀合作农户入驻」输入邀请码，填写农场信息并拍照上传身份与产地证明。',
    '平台资质审核通过并完成开通后，即可从「我的 → 商家工作台」免密进入管理商品、开播与自提核销。',
  ] },
  { id: 'cancel', category: 'shopping', title: '如何取消待付款订单？', steps: [
    '在「我的订单」中选择待付款订单，点击「取消订单」并确认。',
    '已付款订单请使用订单详情里可用的售后选项。',
  ] },
  { id: 'login', category: 'account', title: '怎样登录并查看个人资料？', steps: [
    '在「我的」选择登录，并按照登录页提示操作。',
    '登录后，从「我的」头像区或「设置」进入个人资料。',
  ] },
  { id: 'invoice', category: 'payment', title: '支付失败或需要开票怎么办？', steps: [
    '支付失败时，请先在「我的订单」核对支付状态，再按页面操作。',
    '如需开票，请通过在线客服咨询，准备对应订单号及开票抬头。',
  ] },
  { id: 'discounts', category: 'offers', title: '如何确认商品优惠？', steps: [
    '商品详情会显示已展示的价格优惠。活动门槛和适用范围以活动说明为准。',
    '提交订单前，核对结算页显示的实际应付金额。',
  ] },
  { id: 'feedback', category: 'other', title: '如何提交意见或反馈问题？', steps: [
    '在小程序「我的」中联系在线客服，或在「设置」选择「意见反馈」。',
    '描述遇到的问题和出现的位置。有订单问题时可准备关联订单号。',
  ] },
  { id: 'merchant-cost', category: 'merchant', title: '入驻需要收费吗？', steps: [
    '请通过在线客服确认适用于您的经营类目和合作方式。入驻相关费用以正式规则和签署的协议为准。',
  ] },
  { id: 'merchant-review', category: 'merchant', title: '审核一般需要多长时间？', steps: [
    '提交后可在商家后台的资质认证页面查看进度。审核时间取决于材料完整度和审核情况。',
    '如收到补充材料的通知，可在商家后台完善资料后重新提交。',
  ] },
  { id: 'merchant-farmer', category: 'merchant', title: '个人农户可以入驻吗？', steps: [
    '个人农户可先咨询适用的入驻方式。请准备身份及产地、产品信息，并根据所售品类提供相应资质。',
  ] },
]

export const onboardingQuestions = helpArticles.filter(article => article.id.startsWith('merchant-'))
