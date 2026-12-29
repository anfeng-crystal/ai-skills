"""Validate ordinary Cosmic page export packages and compare native XML payloads."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import PurePosixPath
from xml.etree import ElementTree
from zipfile import ZipFile

MAX_PACKAGE = 50 * 1024 * 1024
MAX_XML = 20 * 1024 * 1024


@dataclass(frozen=True)
class Page:
    code: str
    design: dict
    entity: dict
    shared: bool = False


def file_sha256(path):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical(element):
    """Normalize export indentation without discarding attributes or element order."""
    return (
        element.tag, tuple(sorted(element.attrib.items())), (element.text or "").strip(),
        tuple((canonical(child), (child.tail or "").strip()) for child in element),
    )


def read_package(path, *, resolve_shared=None):
    if path.suffix.lower() != ".zip" or not path.is_file() or path.stat().st_size > MAX_PACKAGE:
        raise ValueError("请传入不超过 50 MB 的普通页面元数据 ZIP")
    with ZipFile(path) as package:
        members = package.infolist()
        if sum(item.file_size for item in members) > MAX_PACKAGE:
            raise ValueError("ZIP 解包内容超过 50 MB")
        paths = [item.filename for item in members]
        if len(set(paths)) != len(paths):
            raise ValueError("ZIP 中存在重名成员")
        main = {}
        language = set()
        form_language_only = True
        for member in members:
            name = PurePosixPath(member.filename)
            if name.is_absolute() or ".." in name.parts or "\\" in member.filename:
                raise ValueError("ZIP 中的成员路径不合法")
            if member.is_dir():
                continue
            if name.suffix.lower() not in {".dym", ".dymx"} or member.file_size > MAX_XML:
                raise ValueError("此子命令只接受包含 .dym 和 .dymx 的普通页面元数据 ZIP")
            data = package.read(member)
            if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
                raise ValueError("页面元数据 XML 包含非原生声明")
            root = ElementTree.fromstring(data)
            if root.tag != "DeployMetadata":
                raise ValueError("ZIP 成员不是平台页面元数据")
            number = name.name.split(".", 1)[0]
            version = root.findtext("Version")
            if name.suffix == ".dymx":
                side_units = root.findall("./DesignMetas/*")
                if not side_units or any(unit.findtext("Number") != number for unit in side_units):
                    raise ValueError(f"{number} 的语言包与声明不符")
                if (len(side_units) != 1 or side_units[0].tag != "DesignFormMetaL"
                        or side_units[0].findtext("Id") != root.findtext("Id")):
                    form_language_only = False
                language.add((number, root.findtext("Id"), version))
                continue
            form = root.findall("./DesignMetas/DesignFormMeta")
            entity = root.findall("./DesignMetas/DesignEntityMeta")
            if number in main or len(form) != 1 or len(entity) > 1 or (not entity and resolve_shared is None):
                raise ValueError("每个页面须有唯一表单和实体设计定义")
            if form[0].findtext("Number") != number or not all(
                root.findtext(key) for key in ("Id", "BizappId", "BizunitId", "Version")
            ):
                raise ValueError(f"{number} 的页面标识、应用或功能分组不完整")
            main[number] = (root, unit_payload(form[0]), unit_payload(entity[0]) if entity else None)
    if not main or language - {
        (code, root.findtext("Id"), root.findtext("Version")) for code, (root, _, _) in main.items()
    }:
        raise ValueError("页面包为空或存在缺少同版本主包的语言包")
    scopes = {(root.findtext("BizappId"), root.findtext("BizunitId")) for root, _, _ in main.values()}
    if len(scopes) != 1:
        raise ValueError("一个导入批次须属于同一应用及功能分组")
    scope = scopes.pop()
    pages = []
    for code, (root, design, entity) in main.items():
        shared = entity is None
        if shared:
            # A layout ZIP must resolve its existing external entity after package validation.
            if len(main) != 1 or not form_language_only or len(root.findall("./DesignMetas/*")) != 1:
                raise ValueError("共享实体页面须为单表单包，语言包只能包含对应表单")
            entity_id = shared_reference(root, design)
            entity = resolve_shared(code, design["id"], entity_id, *scope)
        pages.append(Page(code, design, entity, shared=shared))
    return scope, pages, file_sha256(path)


def shared_reference(root, design):
    form = root.find("./DesignMetas/DesignFormMeta")
    xml = form.find("DataXml/FormMetadata")
    entity_id = form.findtext("EntityId")
    if (len(form.findall("EntityId")) != 1 or not (entity_id or "").strip() or entity_id == design["id"]
            or root.findtext("Id") != design["id"] or root.findtext("Version") != design["version"]
            or form.findtext("BizappId") != root.findtext("BizappId")
            or xml is None or xml.findtext("Id") != design["id"] or xml.findtext("Key") != design["number"]
            or xml.findtext("EntityId", entity_id) != entity_id
            or xml.findtext("BizappId", root.findtext("BizappId")) != root.findtext("BizappId")):
        raise ValueError("共享实体页面的表单、版本、应用或实体引用不一致")
    return entity_id


def unit_payload(node):
    payload = node.find("DataXml")
    if payload is None or len(payload) != 1 or not node.findtext("Id") or not node.findtext("Version"):
        raise ValueError("页面设计定义缺少唯一 XML、ID 或版本")
    return {
        "number": node.findtext("Number"), "id": node.findtext("Id"),
        "version": node.findtext("Version"), "xml": canonical(payload[0]),
    }
