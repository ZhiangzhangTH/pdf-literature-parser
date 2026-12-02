# 推送到 GitHub 的步骤

目标：让评审在**未登录**状态下打开链接就能看到 `pdf-literature-parser/`。仓库已在本机初始化并完成首次提交，只差建远程仓库和推送。

## 1. 在 GitHub 建仓库

打开 <https://github.com/new>，填写：

- Repository name：`pdf-literature-parser`（与目录名一致，链接更直观）
- Visibility：**Public**（私有仓库评审打不开，不得分）
- 不要勾选 "Add a README"、".gitignore"、"license"（本地已有内容，勾选会造成推送冲突）

## 2. 推送

在本目录（`repo/`）执行，把 `<你的用户名>` 换成 `ZhiangzhangTH`：

```bash
git remote add origin https://github.com/ZhiangzhangTH/pdf-literature-parser.git
git branch -M main
git push -u origin main
```

首次推送会要求登录：用 GitHub 用户名 + Personal Access Token（Settings → Developer settings → Personal access tokens），密码方式已停用。

## 3. 回填链接

推送成功后执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\finish.ps1
```

脚本会读取 `git remote get-url origin`，在仓库根和提交包根各写一份 `GITHUB_URL.txt`（无 BOM，第一行为链接）。提交给平台的是 `pdf-literature-parser/`，它已经带上这个文件。

## 4. 自查（题面要求）

用无痕窗口打开 `https://github.com/ZhiangzhangTH/pdf-literature-parser`，确认：

- [ ] 未登录可见，README 正常渲染
- [ ] 能直接看到 `pdf-literature-parser/SKILL.md`
- [ ] `pdf-literature-parser/GITHUB_URL.txt` 第一行是仓库链接
- [ ] 仓库里没有 `__pycache__`、PDF 原文与运行输出

## 说明

- 提交时推送的是本目录，不是整个工作区；`pydeps/`、`dist/`、案例 PDF 都已被 `.gitignore` 排除。
- 首次提交的作者信息用了 `ZhiangzhangTH <ZhiangzhangTH@users.noreply.github.com>`；想改成自己的邮箱，可在推送前执行 `git commit --amend --reset-author`（会提示输入身份）。
- 若仓库名不用 `pdf-literature-parser`，`finish.ps1` 仍以实际远程地址为准，无需改脚本。
