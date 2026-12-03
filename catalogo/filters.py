from itertools import chain

from django import forms
from django.http import QueryDict

from .brands import brand_key, find_search_brand, fold_text
from .models import Watch


def facet_choices(labels):
    choices = {}
    for label in labels:
        if key := fold_text(label):
            choices.setdefault(key, label)
    return dict(sorted(choices.items()))


def matches_terms(terms, fields):
    return all(any(term in field for field in fields) for term in terms)


class CatalogFilters(forms.Form):
    facet_names = ("marca", "linha", "modelo", "genero")
    legacy_labels = {"nome": "Nome contém", "detalhes": "Detalhes contêm"}
    sort_choices = [("", "Mais recentes"), ("nome-asc", "Nome de A a Z"), ("nome-desc", "Nome de Z a A")]

    q = forms.CharField(
        label="Buscar acessórios", max_length=160, required=False,
        widget=forms.SearchInput(attrs={"placeholder": "Nome, marca, detalhes…", "autocomplete": "off"}),
    )
    # Preserve the hidden fields used by previously shared filter URLs.
    nome = forms.CharField(max_length=120, required=False, widget=forms.HiddenInput)
    detalhes = forms.CharField(max_length=120, required=False, widget=forms.HiddenInput)
    marca = forms.MultipleChoiceField(label="Marca", required=False, widget=forms.CheckboxSelectMultiple)
    linha = forms.MultipleChoiceField(label="Linha", required=False, widget=forms.CheckboxSelectMultiple)
    modelo = forms.MultipleChoiceField(label="Modelo", required=False, widget=forms.CheckboxSelectMultiple)
    genero = forms.MultipleChoiceField(label="Gênero", required=False, widget=forms.CheckboxSelectMultiple)
    ordem = forms.ChoiceField(label="Ordenar", required=False, choices=sort_choices)

    def __init__(self, data, watches, logo_brands):
        self.choices = {
            "marca": facet_choices(chain(
                (brand.name for brand in logo_brands), (watch.brand.name for watch in watches if watch.brand_id),
            )),
            "linha": dict(Watch.Line.choices),
            "modelo": facet_choices(watch.model for watch in watches),
            "genero": dict(Watch.Gender.choices),
        }
        data = data.copy()
        for name, choices in self.choices.items():
            values = set(map(fold_text, data.getlist(name)))
            if name == "marca":
                # Keep filter links using a spelling that was merged during the brand migration.
                keys = {brand_key(value) or value for value in values}
                values = {value for value in choices if (brand_key(value) or value) in keys}
            data.setlist(name, [value for value in choices if value in values])
        if data.get("ordem") not in dict(self.sort_choices):
            data["ordem"] = ""

        super().__init__(data)
        for name, choices in self.choices.items():
            self.fields[name].choices = choices.items()
        self.full_clean()
        self.search_query = fold_text(self.cleaned_data.get("q", ""))
        self.search_brand = find_search_brand(self.search_query, self.choices["marca"], logo_brands)

    @property
    def display_brand(self):
        brands = self.cleaned_data["marca"]
        if len(brands) == 1:
            return self.choices["marca"][brands[0]]
        if not brands and self.search_brand:
            return self.search_brand.name

    def query_params(self):
        params = QueryDict(mutable=True)
        for name in ("q", *self.legacy_labels, "ordem"):
            if value := self.cleaned_data.get(name):
                params[name] = value
        for name in self.facet_names:
            if values := self.cleaned_data[name]:
                params.setlist(name, values)
        return params

    def active_options(self):
        for name, label in self.legacy_labels.items():
            if value := self.cleaned_data.get(name):
                yield name, value, f"{label} {value}"
        for name in self.facet_names:
            for value in self.cleaned_data[name]:
                yield name, value, self.choices[name][value]

    def matching_watches(self, watches):
        filters = self.cleaned_data
        terms = self.search_query.split()
        search_brand_key = brand_key(fold_text(self.search_brand.name)) if self.search_brand else ""
        other_terms = self.search_brand.remaining_terms(self.search_query) if self.search_brand else []
        name_filter = fold_text(filters.get("nome", ""))
        details_filter = fold_text(filters.get("detalhes", ""))
        selections = {name: set(filters[name]) for name in self.facet_names}
        counts = {name: dict.fromkeys(options, 0) for name, options in self.choices.items()}
        matches = []
        for watch in watches:
            name, details, model = map(fold_text, (watch.name, watch.details, watch.model))
            brand = fold_text(watch.brand.name) if watch.brand_id else ""
            if name_filter not in name or details_filter not in details:
                continue
            if terms:
                fields = (name, details, brand, model, fold_text(watch.get_gender_display()), watch.gender)
                if not matches_terms(terms, fields) and not (
                    search_brand_key and brand_key(brand) == search_brand_key and matches_terms(other_terms, fields)
                ):
                    continue

            values = {"marca": brand, "linha": watch.line, "modelo": model, "genero": watch.gender}
            excluded = [facet for facet, selected in selections.items() if selected and values[facet] not in selected]
            if len(excluded) > 1:
                continue
            if not excluded:
                matches.append(watch)
            # A watch excluded by just one group still counts toward that group's options.
            for facet in excluded or self.facet_names:
                if values[facet] in counts[facet]:
                    counts[facet][values[facet]] += 1

        if order := filters["ordem"]:
            matches.sort(key=lambda watch: fold_text(watch.name), reverse=order == "nome-desc")
        return matches, counts
